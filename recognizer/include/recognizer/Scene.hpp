#pragma once
#include <nlohmann/json.hpp>
#include <filesystem>
#include <map>
#include <string>
#include <vector>

namespace recognizer {
using Json = nlohmann::json;
namespace fs = std::filesystem;


struct Object {
    std::string id, operation, base, tool, material;
    fs::path brep;
};

struct Body {
    std::string id, object, material;
    Json metadata = Json::object();
};


class SceneReader {
public:
    explicit SceneReader(const fs::path& filename);
    const std::map<std::string, Object>& objects() const { return objects_; }
    const Json& settings() const { return settings_; }
    const Object& object(const std::string& id) const;
    const std::vector<Body>& bodies() const { return bodies_; }
private:
    std::map<std::string, Object> objects_;
    std::vector<Body> bodies_;
    Json settings_ = Json::object();
};
}
