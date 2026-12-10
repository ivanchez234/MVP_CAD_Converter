#include "recognizer/Scene.hpp"
#include <fstream>
#include <functional>
#include <set>
#include <stdexcept>

namespace recognizer {
SceneReader::SceneReader(const fs::path& filename) {
    std::ifstream input(filename);
    if (!input) throw std::runtime_error("Cannot open input JSON: " + filename.string());
    Json document; input >> document;
    if (document.contains("settings")) {
        settings_ = document.at("settings");
        if (!settings_.is_object()) throw std::runtime_error("settings must be an object");
        for (const auto& [field, value] : settings_.items())
            if (field != "world_material" && field != "world_material_name" && field != "world_material_definition" && field != "source_commands" && field != "scoring_grid")
                throw std::runtime_error("Unknown scene setting: " + field);
        document.erase("settings");
    }
    // The public format groups geometry by physical part. Normalize to scoped
    // internal node IDs, allowing the same local names in different parts.
    if (document.is_object() && document.contains("objects") && document["objects"].is_array()) {
        if (document.size() != 1 || document["objects"].empty())
            throw std::runtime_error("Expected a nonempty 'objects' array of parts");
        Json normalized = {{"objects",Json::object()},{"bodies",Json::array()}};
        std::size_t index = 0;
        for (const auto& part : document["objects"]) {
            if (!part.is_object()) throw std::runtime_error("Each part must be an object");
            for (const auto& [field,value] : part.items())
                if (field != "id" && field != "material" && field != "objects" && field != "material_definition" && field != "material_name" && field != "detector" && field != "parent")
                    throw std::runtime_error("Unknown part field: " + field);
            const auto id = part.at("id").get<std::string>();
            const auto& nodes = part.at("objects");
            if (!nodes.is_object() || nodes.empty())
                throw std::runtime_error(id + ": expected a nonempty local objects dictionary");
            const auto prefix = "part[" + std::to_string(index++) + "]/" + id + "/";
            std::set<std::string> localUsed;
            for (const auto& [key,node] : nodes.items()) {
                if (!node.is_object() || key.empty()) throw std::runtime_error(id + ": invalid local object");
                Json scoped = node;
                if (node.contains("operation")) {
                    for (const auto& field : {"base","tool"}) {
                        const auto dependency = node.at(field).get<std::string>();
                        if (!nodes.contains(dependency))
                            throw std::runtime_error(id + "/" + key + ": missing local reference: " + dependency);
                        localUsed.insert(dependency);
                        scoped[field] = prefix + dependency;
                    }
                }
                normalized["objects"][prefix + key] = std::move(scoped);
            }
            std::vector<std::string> results;
            for (const auto& [key,node] : nodes.items())
                if (!localUsed.count(key)) results.push_back(key);
            if (results.size() != 1)
                throw std::runtime_error(id + ": expected exactly one final result in local objects");
            Json body = {{"id",id},{"object",prefix + results.front()}};
            for (const auto& field : {"material", "material_definition", "material_name", "detector", "parent"})
                if (part.contains(field)) body[field] = part[field];
            normalized["bodies"].push_back(std::move(body));
        }
        document = std::move(normalized);
    }
    if (!document.is_object() || !document.contains("objects") ||
        !document["objects"].is_object() || document["objects"].empty())
        throw std::runtime_error("Input must contain a nonempty 'objects' dictionary");
    for (const auto& [field, value] : document.items())
        if (field != "objects" && field != "bodies")
            throw std::runtime_error("Unknown input field: " + field);
    const auto folder = fs::weakly_canonical(filename).parent_path();
    for (const auto& [id, node] : document["objects"].items()) {
        if (!node.is_object() || id.empty()) throw std::runtime_error("Invalid object: " + id);
        for (const auto& [field, value] : node.items())
            if (field != "brep" && field != "material" && field != "operation" && field != "base" && field != "tool")
                throw std::runtime_error(id + ": unknown input field '" + field + "'");
        Object obj; obj.id = id; obj.material = node.value("material", std::string{});
        if (node.contains("brep")) {
            if (node.contains("operation") || node.contains("base") || node.contains("tool"))
                throw std::runtime_error(id + ": BREP and operation cannot coexist");
            fs::path relative = node.at("brep").get<std::string>();
            if (relative.empty() || relative.is_absolute()) throw std::runtime_error(id + ": expected relative BREP path");
            obj.brep = fs::weakly_canonical(folder / relative);
            auto rel = obj.brep.lexically_relative(folder);
            if (rel.empty() || *rel.begin() == "..") throw std::runtime_error(id + ": BREP is outside input directory");
        } else {
            obj.operation = node.at("operation").get<std::string>();
            obj.base = node.at("base").get<std::string>();
            obj.tool = node.at("tool").get<std::string>();
            if (obj.operation != "union" && obj.operation != "difference" && obj.operation != "intersection")
                throw std::runtime_error(id + ": unsupported operation '" + obj.operation + "'");
        }
        objects_.emplace(id, std::move(obj));
    }
    std::set<std::string> used;
    std::map<std::string, int> state;
    std::map<std::string, std::size_t> expanded;
    std::function<void(const std::string&, int)> visit = [&](const std::string& id, int depth) {
        if (depth > 256) throw std::runtime_error(id + ": operation depth exceeds 256");
        if (state[id] == 1) throw std::runtime_error(id + ": cyclic operation references");
        if (state[id] == 2) return;
        state[id] = 1;
        const auto& obj = object(id);
        if (!obj.operation.empty()) {
            for (const auto& dep : {obj.base, obj.tool}) { used.insert(dep); visit(dep, depth + 1); }
        }
        expanded[id] = obj.operation.empty() ? 1 : 1 + expanded.at(obj.base) + expanded.at(obj.tool);
        if (expanded[id] > 100000) throw std::runtime_error(id + ": expanded Boolean tree exceeds 100000 nodes");
        state[id] = 2;
    };
    for (const auto& [id, obj] : objects_) visit(id, 0);
    if (document.contains("bodies")) {
        const auto& bodies = document.at("bodies");
        if (!bodies.is_array() || bodies.empty())
            throw std::runtime_error("'bodies' must be a nonempty array of selected physical parts");
        std::set<std::string> bodyIds;
        for (const auto& node : bodies) {
            if (!node.is_object()) throw std::runtime_error("Invalid body record");
            for (const auto& [field, value] : node.items())
                if (field != "id" && field != "object" && field != "material" && field != "material_definition" && field != "material_name" && field != "detector" && field != "parent")
                    throw std::runtime_error("Unknown body field: " + field);
            Body body;
            body.id = node.at("id").get<std::string>();
            body.object = node.at("object").get<std::string>();
            if (body.id.empty() || !bodyIds.insert(body.id).second)
                throw std::runtime_error("Empty or duplicate body ID: " + body.id);
            const auto& geometry = object(body.object);
            body.material = node.value("material", geometry.material);
            body.metadata = node;
            bodies_.push_back(std::move(body));
        }
    } else {
        // Compatibility with earlier manifests containing only geometry nodes.
        for (const auto& [id, obj] : objects_)
            if (!used.count(id)) bodies_.push_back({id, id, obj.material});
    }
}
const Object& SceneReader::object(const std::string& id) const {
    auto it = objects_.find(id);
    if (it == objects_.end()) throw std::runtime_error("Missing object reference: " + id);
    return it->second;
}
}
