#pragma once
#include "Scene.hpp"
#include <TopoDS_Shape.hxx>
#include <gp_Trsf.hxx>
#include <optional>
#include <stdexcept>

namespace recognizer 
{
class GeometryStore
{
public:
    explicit GeometryStore(const SceneReader& scene) : scene_(scene) {}
    const TopoDS_Shape& shape(const std::string& id);
    static double volume(const TopoDS_Shape& shape);
    static Json bounds(const TopoDS_Shape& shape);
private:
    const SceneReader& scene_;
  
    std::map<std::string, TopoDS_Shape> cache_;
};


struct Primitive {
    Json shape;
    gp_Trsf localToWorld;
};


class RecognitionError : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

class PrimitiveRecognizer {
public:
    Primitive recognize(const TopoDS_Shape& shape, const std::string& id) const;
    bool matches(const TopoDS_Shape& shape, const TopoDS_Shape& candidate) const;
};


// Finite analytic surface cells complement GEOUNED's decomposition. Every
// accepted expression is checked against the original solid in both directions.
class CsgRecognizer {
public:
    Primitive recognize(const TopoDS_Shape& shape, const std::string& id) const;
private:
    std::optional<Primitive> surfaceCell(const TopoDS_Shape& shape) const;
    PrimitiveRecognizer primitives_;
};

class DecompositionPlanner {
public:
    Json inspect(const SceneReader& scene) const;
};

Json transformJson(const gp_Trsf& transform);
}
