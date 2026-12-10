#include "recognizer/Geometry.hpp"
#include <BRepAdaptor_Surface.hxx>
#include <BRepBuilderAPI_Transform.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepPrimAPI_MakeBox.hxx>
#include <BRepPrimAPI_MakeCylinder.hxx>
#include <BRepPrimAPI_MakeCone.hxx>
#include <BRepPrimAPI_MakeSphere.hxx>
#include <BRepPrimAPI_MakeTorus.hxx>
#include <TopExp_Explorer.hxx>
#include <TopTools_ListOfShape.hxx>
#include <TopoDS.hxx>
#include <gp_Pln.hxx>
#include <gp_Cylinder.hxx>
#include <gp_Cone.hxx>
#include <gp_Sphere.hxx>
#include <gp_Torus.hxx>
#include <Standard_Failure.hxx>
#include <algorithm>
#include <cmath>
#include <sstream>

namespace recognizer {
namespace {
gp_Trsf frame(const gp_Ax3& axes) {
    gp_Trsf result; result.SetTransformation(axes); result.Invert(); return result;
}
TopoDS_Shape placed(const TopoDS_Shape& shape, const gp_Trsf& transform) {
    return BRepBuilderAPI_Transform(shape, transform, true).Shape();
}
TopoDS_Shape localShape(const TopoDS_Shape& shape, const gp_Ax3& axes) {
    return placed(shape, frame(axes).Inverted());
}
gp_Ax3 centered(const gp_Ax3& axes, double z) {
    return gp_Ax3(axes.Location().Translated(gp_Vec(axes.Direction()) * z), axes.Direction(), axes.XDirection());
}
bool parallel(const gp_Dir& a, const gp_Dir& b) { return std::abs(a.Dot(b)) > 1.0 - 1e-10; }
}

bool PrimitiveRecognizer::matches(const TopoDS_Shape& original, const TopoDS_Shape& candidate) const {
    const double volume = GeometryStore::volume(original);
    const double tolerance = std::max(1e-9, volume * 1e-8);
    if (std::abs(GeometryStore::volume(candidate) - volume) > tolerance) return false;
    // Matching dimensions/volume alone cannot distinguish holes or rearranged solids.
    auto differenceVolume = [](const TopoDS_Shape& a, const TopoDS_Shape& b) {
        TopTools_ListOfShape arguments, tools; arguments.Append(a); tools.Append(b);
        BRepAlgoAPI_Cut cut; cut.SetArguments(arguments); cut.SetTools(tools);
        cut.SetNonDestructive(true); cut.Build();
        if (!cut.IsDone()) throw std::runtime_error("Primitive comparison Boolean failed");
        return std::abs(GeometryStore::volume(cut.Shape()));
    };
    return differenceVolume(original,candidate) <= tolerance && differenceVolume(candidate,original) <= tolerance;
}

Primitive PrimitiveRecognizer::recognize(const TopoDS_Shape& shape, const std::string& id) const {
    int solids = 0;
    for (TopExp_Explorer it(shape, TopAbs_SOLID); it.More(); it.Next()) ++solids;
    if (solids != 1) throw RecognitionError(id + ": expected one solid in BREP; found " + std::to_string(solids) + ". Mesh export is disabled.");
    std::vector<gp_Dir> normals;
    std::vector<gp_Cylinder> cylinders;
    std::vector<gp_Cone> cones;
    std::vector<gp_Sphere> spheres;
    std::vector<gp_Torus> tori;
    std::map<int,int> surfaceCounts;
    bool allPlanes = true;
    for (TopExp_Explorer it(shape, TopAbs_FACE); it.More(); it.Next()) {
        BRepAdaptor_Surface surface(TopoDS::Face(it.Current()));
        const auto type = surface.GetType(); ++surfaceCounts[static_cast<int>(type)];
        allPlanes = allPlanes && type == GeomAbs_Plane;
        if (type == GeomAbs_Plane) {
            auto normal = surface.Plane().Axis().Direction();
            if (std::none_of(normals.begin(), normals.end(), [&](const auto& n){return parallel(n,normal);})) normals.push_back(normal);
        } else if (type == GeomAbs_Cylinder) cylinders.push_back(surface.Cylinder());
        else if (type == GeomAbs_Cone) cones.push_back(surface.Cone());
        else if (type == GeomAbs_Sphere) spheres.push_back(surface.Sphere());
        else if (type == GeomAbs_Torus) tori.push_back(surface.Torus());
    }
    auto accept = [&](Json description, const TopoDS_Shape& candidate, const gp_Ax3& axes) -> std::optional<Primitive> {
        try {
            auto transform = frame(axes);
            if (matches(shape, placed(candidate, transform))) return Primitive{std::move(description), transform};
        } catch (const Standard_Failure&) { /* Candidate does not represent this solid. */ }
        return std::nullopt;
    };
    try {
        if (allPlanes && normals.size() == 3 && std::abs(normals[0].Dot(normals[1])) < 1e-10 &&
            std::abs(normals[0].Dot(normals[2])) < 1e-10 && std::abs(normals[1].Dot(normals[2])) < 1e-10) {
            gp_Ax3 axes(gp_Pnt(0,0,0), gp_Dir(gp_Vec(normals[0]).Crossed(gp_Vec(normals[1]))), normals[0]);
            auto box = GeometryStore::bounds(localShape(shape, axes));
            double x=box[1][0].get<double>()-box[0][0].get<double>();
            double y=box[1][1].get<double>()-box[0][1].get<double>();
            double z=box[1][2].get<double>()-box[0][2].get<double>();
            gp_Pnt center((box[1][0].get<double>()+box[0][0].get<double>())/2,
                          (box[1][1].get<double>()+box[0][1].get<double>())/2,
                          (box[1][2].get<double>()+box[0][2].get<double>())/2);
            center.Transform(frame(axes)); axes.SetLocation(center);
            if (x>0 && y>0 && z>0) {
                auto candidate=BRepPrimAPI_MakeBox(gp_Pnt(-x/2,-y/2,-z/2),x,y,z).Shape();
                if(auto found=accept({{"type","box"},{"size",{x,y,z}}},candidate,axes)) return *found;
            }
        }
        for (const auto& cylinder : cylinders) {
            const auto axes=cylinder.Position();
            const auto box=GeometryStore::bounds(localShape(shape,axes));
            const double low=box[0][2], high=box[1][2], height=high-low, radius=cylinder.Radius();
            if (height<=0) continue;
            const auto center=centered(axes,(low+high)/2);
            auto candidate=BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0,0,-height/2),gp_Dir(0,0,1)),radius,height).Shape();
            if(auto found=accept({{"type","cylinder"},{"radius",radius},{"height",height}},candidate,center)) return *found;
            for(const auto& inner:cylinders) {
                if(inner.Radius()>=radius) continue;
                auto hole=BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0,0,-height/2),gp_Dir(0,0,1)),inner.Radius(),height).Shape();
                auto tube=BRepAlgoAPI_Cut(candidate,hole).Shape();
                if(auto found=accept({{"type","cylinder"},{"radius",radius},{"inner_radius",inner.Radius()},{"height",height}},tube,center)) return *found;
            }
        }
        for(const auto& cone:cones) {
            const auto axes=cone.Position(); auto box=GeometryStore::bounds(localShape(shape,axes));
            double low=box[0][2],high=box[1][2],height=high-low;
            double r0=cone.RefRadius()+low*std::tan(cone.SemiAngle()),r1=cone.RefRadius()+high*std::tan(cone.SemiAngle());
            if (height<=0 || r0 < -1e-7 || r1 < -1e-7) continue;
            r0=std::max(0.0,r0);r1=std::max(0.0,r1);
            auto candidate=BRepPrimAPI_MakeCone(gp_Ax2(gp_Pnt(0,0,-height/2),gp_Dir(0,0,1)),r0,r1,height).Shape();
            if(auto found=accept({{"type","cone"},{"radius_bottom",r0},{"radius_top",r1},{"height",height}},candidate,centered(axes,(low+high)/2))) return *found;
            std::vector<std::pair<double,double>> innerRadii;
            for (const auto& inner : cones) {
                auto radiusAt = [&](double z) {
                    gp_Pnt point = axes.Location().Translated(gp_Vec(axes.Direction()) * z);
                    double coordinate = gp_Vec(inner.Location(),point).Dot(gp_Vec(inner.Axis().Direction()));
                    return inner.RefRadius() + coordinate * std::tan(inner.SemiAngle());
                };
                innerRadii.emplace_back(radiusAt(low),radiusAt(high));
            }
            for (const auto& inner : cylinders) innerRadii.emplace_back(inner.Radius(),inner.Radius());
            for (auto [inner0,inner1] : innerRadii) {
                if (inner0 < -1e-7 || inner1 < -1e-7) continue;
                inner0=std::max(0.0,inner0);inner1=std::max(0.0,inner1);
                if (inner0>=r0 || inner1>=r1 || (inner0==0 && inner1==0)) continue;
                TopoDS_Shape hole;
                gp_Ax2 holeAxis(gp_Pnt(0,0,-height/2),gp_Dir(0,0,1));
                if (std::abs(inner0-inner1)<1e-10) hole=BRepPrimAPI_MakeCylinder(holeAxis,inner0,height).Shape();
                else hole=BRepPrimAPI_MakeCone(holeAxis,inner0,inner1,height).Shape();
                auto shell=BRepAlgoAPI_Cut(candidate,hole).Shape();
                Json description={{"type","cone"},{"radius_bottom",r0},{"radius_top",r1},
                    {"inner_radius_bottom",inner0},{"inner_radius_top",inner1},{"height",height}};
                if (auto found=accept(description,shell,centered(axes,(low+high)/2))) return *found;
            }
        }
        for(const auto& sphere:spheres) {
            const double radius=sphere.Radius();auto candidate=BRepPrimAPI_MakeSphere(radius).Shape();
            if(auto found=accept({{"type","sphere"},{"radius",radius}},candidate,sphere.Position())) return *found;
            for(const auto& inner:spheres) {
                if(inner.Radius()>=radius) continue;
                auto shell=BRepAlgoAPI_Cut(candidate,BRepPrimAPI_MakeSphere(inner.Radius()).Shape()).Shape();
                if(auto found=accept({{"type","sphere"},{"radius",radius},{"inner_radius",inner.Radius()}},shell,sphere.Position())) return *found;
            }
        }
        for(const auto& torus:tori) {
            if(torus.MajorRadius()<=torus.MinorRadius()) continue;
            auto candidate=BRepPrimAPI_MakeTorus(torus.MajorRadius(),torus.MinorRadius()).Shape();
            if(auto found=accept({{"type","torus"},{"major_radius",torus.MajorRadius()},{"minor_radius",torus.MinorRadius()}},candidate,torus.Position())) return *found;
        }
    } catch(const Standard_Failure& error) {
        throw RecognitionError(id + ": primitive recognition failed: " + error.GetMessageString());
    }
    std::ostringstream reason;
    reason << id << ": cannot represent BREP as a full box/cylinder/cone/sphere/torus. Face types:";
    const char* names[]={"plane","cylinder","cone","sphere","torus","bezier","bspline","revolution","extrusion","offset","other"};
    for(const auto& [type,count]:surfaceCounts) reason << ' ' << (type>=0 && type<11?names[type]:"unknown") << '=' << count;
    reason << ". Partial primitives and other shapes are unsupported; mesh export is disabled.";
    throw RecognitionError(reason.str());
}
}