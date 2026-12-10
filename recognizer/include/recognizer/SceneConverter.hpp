#pragma once
#include "Geometry.hpp"
#include <set>

namespace recognizer {
class SceneConverter {
public:
    SceneConverter(const SceneReader& scene, std::string defaultMaterial = "");
    Json convert();
private:
    Json expression(const std::string& id);
    std::string allocateId(const std::string& preferred);
    const SceneReader& scene_;
    GeometryStore geometry_;
    CsgRecognizer recognizer_;
    std::map<std::string, Primitive> primitives_;
    std::map<std::string, Json> expressions_;
    std::set<std::string> ids_;
    std::string defaultMaterial_;
};
class JsonWriter {
public:
    static void write(const Json& scene, const fs::path& filename);
};
}
