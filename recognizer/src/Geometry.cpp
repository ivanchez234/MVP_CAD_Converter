#include "recognizer/Geometry.hpp"
#include <set>
#include <BRepTools.hxx>
#include <BRep_Builder.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepGProp.hxx>
#include <GProp_GProps.hxx>
#include <BRepBndLib.hxx>
#include <Bnd_Box.hxx>
#include <BRepAlgoAPI_Cut.hxx>
#include <BRepAlgoAPI_Fuse.hxx>
#include <BRepAlgoAPI_Common.hxx>
#include <Standard_Failure.hxx>
#include <TopTools_ListOfShape.hxx>
#include <cmath>

namespace recognizer {
const TopoDS_Shape& GeometryStore::shape(const std::string& id) 
{
    auto found = cache_.find(id);

    if (found != cache_.end())
    {
        return found->second;
    } 
    const auto& obj = scene_.object(id);
    TopoDS_Shape result;
    try {
        if (obj.operation.empty()) {
            BRep_Builder builder;
            if (!BRepTools::Read(result, obj.brep.string().c_str(), builder))
                throw std::runtime_error("Cannot read BREP: " + obj.brep.string());
        } else {
            const auto& left = shape(obj.base); const auto& right = shape(obj.tool);
            // Preserve cached operands: OCCT may otherwise update their topology.
            auto calculate = [&](auto& operation) {
                TopTools_ListOfShape arguments, tools;
                arguments.Append(left); tools.Append(right);
                operation.SetArguments(arguments); operation.SetTools(tools);
                operation.SetNonDestructive(true); operation.Build();
                if (!operation.IsDone()) throw std::runtime_error("OCCT Boolean operation failed");
                return operation.Shape();
            };
            if (obj.operation == "difference") { BRepAlgoAPI_Cut op; result = calculate(op); }
            else if (obj.operation == "union") { BRepAlgoAPI_Fuse op; result = calculate(op); }
            else { BRepAlgoAPI_Common op; result = calculate(op); }
        }
        if (result.IsNull() || !BRepCheck_Analyzer(result).IsValid() || volume(result) <= 0)
            throw std::runtime_error("Geometry is empty, invalid or has no positive solid volume");
    } catch (const Standard_Failure& error) {
        throw std::runtime_error(id + ": OCCT: " + std::string(error.GetMessageString()));
    } catch (const std::exception& error) {
        throw std::runtime_error(id + ": " + error.what());
    }
    return cache_.emplace(id, result).first->second;
}
double GeometryStore::volume(const TopoDS_Shape& shape) {
    GProp_GProps properties; BRepGProp::VolumeProperties(shape, properties);
    const double value = properties.Mass();
    if (!std::isfinite(value)) throw std::runtime_error("Non-finite volume");
    return value;
}
Json GeometryStore::bounds(const TopoDS_Shape& shape) {
    Bnd_Box box; BRepBndLib::AddOptimal(shape, box, false, false);
    double x0,y0,z0,x1,y1,z1; box.Get(x0,y0,z0,x1,y1,z1);
    return Json::array({Json::array({x0,y0,z0}),Json::array({x1,y1,z1})});
}
Json transformJson(const gp_Trsf& transform) {
    const auto& t = transform.TranslationPart();
    Json matrix = Json::array();
    for (int row=1;row<=3;++row) matrix.push_back({transform.Value(row,1),transform.Value(row,2),transform.Value(row,3)});
    return {{"translation",{t.X(),t.Y(),t.Z()}},
            {"rotation",{{"convention","matrix_active"},{"matrix",matrix}}}};
}
Json DecompositionPlanner::inspect(const SceneReader& scene) const {
    GeometryStore geometry(scene);
    CsgRecognizer recognizer;
    Json result = Json::array();
    std::set<fs::path> inspected;
    for (const auto& [id, object] : scene.objects()) {
        if (!object.operation.empty() || !inspected.insert(object.brep).second) continue;
        try {
            recognizer.recognize(geometry.shape(id), id);
        } catch (const RecognitionError& error) {
            result.push_back({{"brep",object.brep.string()},{"object",id},{"reason",error.what()}});
        }
    }
    return {{"unsupported",result}};
}

}
