#include "recognizer/Geometry.hpp"
#include <BRepAdaptor_Surface.hxx>
#include <BRepAlgoAPI_Common.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepBuilderAPI_Transform.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepPrimAPI_MakeTorus.hxx>
#include <Standard_Failure.hxx>
#include <TopExp_Explorer.hxx>
#include <TopTools_ListOfShape.hxx>
#include <TopoDS.hxx>
#include <algorithm>
#include <array>
#include <cmath>
#include <limits>

namespace recognizer {
namespace {
gp_Trsf frame(const gp_Ax3& axes) {
    gp_Trsf result; result.SetTransformation(axes); result.Invert(); return result;
}
struct Cell {
    TopoDS_Shape solid;
    Json expression;
};
Cell placed(TopoDS_Shape shape, Json description, const gp_Ax3& axes) {
    const auto transform = frame(axes);
    description["transform"] = transformJson(transform);
    return {BRepBuilderAPI_Transform(shape,transform,true).Shape(),std::move(description)};
}
Cell box(const gp_Pnt& center, double x, double y, double z, const gp_Dir& normal=gp_Dir(0,0,1)) {
    return placed(BRepPrimAPI_MakeBox(gp_Pnt(-x/2,-y/2,-z/2),x,y,z).Shape(),
                  {{"type","box"},{"size",{x,y,z}}},gp_Ax3(center,normal));
}
void constrain(Cell& cell, const Cell& tool, bool inside) {
    TopTools_ListOfShape arguments, tools;
    arguments.Append(cell.solid); tools.Append(tool.solid);
    auto calculate = [&](auto& operation) {
        operation.SetArguments(arguments); operation.SetTools(tools);
        operation.SetNonDestructive(true); operation.Build();
        if (!operation.IsDone()) throw std::runtime_error("Analytic cell Boolean failed");
        return operation.Shape();
    };
    TopoDS_Shape result;
    if (inside) { BRepAlgoAPI_Common operation; result = calculate(operation); }
    else { BRepAlgoAPI_Cut operation; result = calculate(operation); }
    cell.solid = result;
    cell.expression = {{"type","boolean"},{"op",inside?"intersect":"subtract"},
                       {"left",std::move(cell.expression)},{"right",tool.expression}};
}
}

Primitive CsgRecognizer::recognize(const TopoDS_Shape& shape, const std::string& id) const {
    try {
        return primitives_.recognize(shape,id);
    } catch (const RecognitionError& error) {
        try {
            if (auto result = surfaceCell(shape)) return *result;
        } catch (const Standard_Failure&) {
            // A failed trial is never published; GEOUNED may split the solid.
        } catch (const std::runtime_error&) {
        }
        throw RecognitionError(std::string(error.what()) + " No verified analytic surface cell found.");
    }
}

std::optional<Primitive> CsgRecognizer::surfaceCell(const TopoDS_Shape& shape) const {
    int solids = 0, faces = 0;
    for (TopExp_Explorer it(shape,TopAbs_SOLID);it.More();it.Next()) ++solids;
    if (solids != 1) return std::nullopt;
    for (TopExp_Explorer it(shape,TopAbs_FACE);it.More();it.Next()) {
        BRepAdaptor_Surface surface(TopoDS::Face(it.Current()));
        auto type = surface.GetType();
        if (++faces > 64 || (type != GeomAbs_Plane && type != GeomAbs_Cylinder &&
                            type != GeomAbs_Sphere && type != GeomAbs_Torus)) return std::nullopt;
    }
    const auto bounds = GeometryStore::bounds(shape);
    const double x0=bounds[0][0], y0=bounds[0][1], z0=bounds[0][2];
    const double x1=bounds[1][0], y1=bounds[1][1], z1=bounds[1][2];
    const gp_Pnt center((x0+x1)/2,(y0+y1)/2,(z0+z1)/2);
    const double diagonal = std::sqrt((x1-x0)*(x1-x0)+(y1-y0)*(y1-y0)+(z1-z0)*(z1-z0));
    if (diagonal <= 0) return std::nullopt;
    const double extent = 4 * diagonal;
    const double tolerance = std::max(1e-7,diagonal*1e-10);
    std::array<gp_Pnt,8> corners;
    for (int i=0;i<8;++i) corners[i]=gp_Pnt(i&1?x1:x0,i&2?y1:y0,i&4?z1:z0);
    Cell cell = box(center,x1-x0,y1-y0,z1-z0);
    int constraints = 0;
    for (TopExp_Explorer it(shape,TopAbs_FACE);it.More();it.Next()) {
        const auto face = TopoDS::Face(it.Current());
        if (face.Orientation()!=TopAbs_FORWARD && face.Orientation()!=TopAbs_REVERSED) return std::nullopt;
        BRepAdaptor_Surface surface(face);
        const bool inside = face.Orientation()==TopAbs_FORWARD;
        Cell tool;
        if (surface.GetType()==GeomAbs_Plane) {
            const auto plane = surface.Plane();
            gp_Dir outward = plane.Axis().Direction();
            if (!inside) outward.Reverse();
            const auto origin = plane.Location();
            // Outer planes which already contain the bounding box add no cut.
            if (std::all_of(corners.begin(),corners.end(),[&](const auto& point) {
                    return gp_Vec(origin,point).Dot(gp_Vec(outward)) <= tolerance;
                })) continue;
            const double distance = gp_Vec(origin,center).Dot(gp_Vec(outward));
            auto projected = center.Translated(gp_Vec(outward)*(-distance));
            tool = box(projected.Translated(gp_Vec(outward)*(-extent/2)),extent,extent,extent,outward);
            constrain(cell,tool,true);
        } else if (surface.GetType()==GeomAbs_Cylinder) {
            const auto cylinder = surface.Cylinder();
            auto axes = cylinder.Position();
            double low=std::numeric_limits<double>::infinity(), high=-low;
            for (const auto& point:corners) {
                const double z=gp_Vec(axes.Location(),point).Dot(gp_Vec(axes.Direction()));
                low=std::min(low,z); high=std::max(high,z);
            }
            low-=tolerance; high+=tolerance;
            const double height=high-low, radius=cylinder.Radius();
            axes.SetLocation(axes.Location().Translated(gp_Vec(axes.Direction())*((low+high)/2)));
            tool=placed(BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0,0,-height/2),gp_Dir(0,0,1)),radius,height).Shape(),
                        {{"type","cylinder"},{"radius",radius},{"height",height}},axes);
            constrain(cell,tool,inside);
        } else if (surface.GetType()==GeomAbs_Sphere) {
            const auto sphere=surface.Sphere();
            tool=placed(BRepPrimAPI_MakeSphere(sphere.Radius()).Shape(),
                        {{"type","sphere"},{"radius",sphere.Radius()}},sphere.Position());
            constrain(cell,tool,inside);
        } else {
            const auto torus=surface.Torus();
            if (torus.MajorRadius()<=torus.MinorRadius()) return std::nullopt;
            tool=placed(BRepPrimAPI_MakeTorus(torus.MajorRadius(),torus.MinorRadius()).Shape(),
                        {{"type","torus"},{"major_radius",torus.MajorRadius()},{"minor_radius",torus.MinorRadius()}},torus.Position());
            constrain(cell,tool,inside);
        }
        ++constraints;
        if (cell.solid.IsNull() || GeometryStore::volume(cell.solid)<=0) return std::nullopt;
    }
    if (constraints && BRepCheck_Analyzer(cell.solid).IsValid() && primitives_.matches(shape,cell.solid))
        return Primitive{std::move(cell.expression),gp_Trsf()};
    return std::nullopt;
}
}
