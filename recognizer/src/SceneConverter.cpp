#include "recognizer/SceneConverter.hpp"
#include <fstream>
#include <algorithm>
#include <regex>
#include <stdexcept>
#include <cmath>
#include <functional>
#include <BRepBuilderAPI_Transform.hxx>

namespace recognizer {
SceneConverter::SceneConverter(const SceneReader& scene, std::string defaultMaterial)
    :scene_(scene),geometry_(scene),defaultMaterial_(std::move(defaultMaterial)) {}
std::string SceneConverter::allocateId(const std::string& preferred) {
    std::string base;
    for(unsigned char c:preferred) base += ((c>='A' && c<='Z') || (c>='a' && c<='z') || (c>='0' && c<='9') || c=='_' || c=='-') ? char(c) : '_';
    if(base.empty() || (base[0]>='0' && base[0]<='9')) base="object_"+base;
    base.resize(std::min<std::size_t>(base.size(),48));
    std::string id=base;
    for(int i=2;!ids_.insert(id).second;++i) id=base+"_"+std::to_string(i);
    return id;
}
Json SceneConverter::expression(const std::string& id) {
    auto found=expressions_.find(id);if(found!=expressions_.end()) return found->second;
    const auto& obj=scene_.object(id);
    Json result;
    if(obj.operation.empty()) {
        Primitive primitive=recognizer_.recognize(geometry_.shape(id),id);
        result=primitive.shape;result["transform"]=transformJson(primitive.localToWorld);
        primitives_.emplace(id,std::move(primitive));
    } else if(obj.base==obj.tool && obj.operation!="difference") {
        result=expression(obj.base);
        if (primitives_.count(obj.base)) primitives_[id] = primitives_.at(obj.base);
    } else {
        std::string operation=obj.operation=="difference"?"subtract":obj.operation=="intersection"?"intersect":"union";
        result={{"type","boolean"},{"op",operation},{"left",expression(obj.base)},{"right",expression(obj.tool)}};
    }
    expressions_[id]=result;return result;
}
namespace {
Json customDefinition(const Json& value, const std::string& name) {
    if (!value.is_object() || value.value("name",std::string{}) != name)
        throw std::runtime_error(name + ": missing or conflicting custom material definition");
    const double density = value.at("density").get<double>();
    if (!std::isfinite(density) || density <= 0) throw std::runtime_error(name + ": invalid density");
    auto composition = value.at("composition");
    auto basis = composition.at("basis").get<std::string>();
    if (basis != "mass" && basis != "atom") throw std::runtime_error(name + ": invalid composition basis");
    const auto& components = composition.at("components");
    if (!components.is_array() || components.empty()) throw std::runtime_error(name + ": empty composition");
    std::set<std::string> elements;
    const std::string symbols = " H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr Rf Db Sg Bh Hs Mt Ds Rg Cn Nh Fl Mc Lv Ts Og ";
    double total = 0;
    for (const auto& row : components) {
        auto element = row.at("element").get<std::string>();
        double fraction = row.at("fraction").get<double>();
        if (element.empty() || symbols.find(" " + element + " ") == std::string::npos ||
            !elements.insert(element).second || !std::isfinite(fraction) || fraction <= 0 || fraction > 1)
            throw std::runtime_error(name + ": invalid element/fraction");
        total += fraction;
    }
    if (std::abs(total - 1) > 1e-3) throw std::runtime_error(name + ": fractions must sum to 1");
    auto state = value.value("state",std::string("solid"));
    if (state != "solid" && state != "liquid" && state != "gas") throw std::runtime_error(name + ": invalid material state");
    Json result = {{"name",name},{"density",density},{"state",state},{"composition",composition}};
    if (value.contains("id")) {
        auto id = value.at("id").get<std::string>();
        if (!std::regex_match(id,std::regex("[A-Za-z_][A-Za-z0-9_-]{0,63}")))
            throw std::runtime_error(name + ": invalid custom material id");
        result["id"] = id;
    }
    if (value.contains("provenance")) result["provenance"] = value.at("provenance").get<std::string>();
    if (state == "gas" && value.contains("extensions") && value["extensions"].contains("JINR_gas")) {
        const auto& temperature = value["extensions"]["JINR_gas"].at("temperature_K");
        if (!temperature.is_number() || !std::isfinite(temperature.get<double>()) || temperature.get<double>() <= 0)
            throw std::runtime_error(name + ": invalid gas temperature");
        result["extensions"]["JINR_gas"] = {{"temperature_K",temperature}};
    }
    return result;
}
Json scoringDefinition(Json detector, const std::string& context, const std::string& fallbackName) {
    if (!detector.is_object()) throw std::runtime_error(context + ": expected scoring definition object");
    detector.erase("type");
    if (!detector.contains("particles")) detector["particles"] = Json::array({"all"});
    auto name = detector.value("name",fallbackName);
    auto quantities = detector.at("quantities");
    if (!std::regex_match(name,std::regex("[A-Za-z_][A-Za-z0-9_-]{0,63}")) ||
        !quantities.is_array() || quantities.empty())
        throw std::runtime_error(context + ": invalid detector definition");
    std::set<std::string> seen;
    for (const auto& q : quantities) {
        auto value = q.get<std::string>();
        if ((value != "energy_deposit" && value != "dose" && value != "spectrum" && value != "effective_dose") || !seen.insert(value).second)
            throw std::runtime_error(context + ": invalid detector quantity");
    }
    const auto& particles = detector.at("particles");
    if (!particles.is_array() || particles.empty())
        throw std::runtime_error(context + ": select detector particles");
    std::set<std::string> particleNames;
    for (const auto& p : particles) {
        auto particle = p.get<std::string>();
        if (!std::regex_match(particle,std::regex("[A-Za-z0-9_+\\-]+")) || !particleNames.insert(particle).second)
            throw std::runtime_error(context + ": invalid detector particle");
    }
    if (seen.count("spectrum")) {
        const auto& spectrum = detector.at("spectrum");
        if (!spectrum.is_object() || spectrum.size() != 4 || !spectrum.at("min_MeV").is_number() ||
            !spectrum.at("max_MeV").is_number() || !spectrum.at("bins").is_number_integer())
            throw std::runtime_error(context + ": invalid spectrum parameters");
        double low = spectrum["min_MeV"], high = spectrum["max_MeV"];
        auto scale = spectrum.at("scale").get<std::string>();
        if (!std::isfinite(low) || !std::isfinite(high) || low < 0 || high <= low || spectrum["bins"] <= 0 ||
            (scale != "log" && scale != "linear") || (scale == "log" && low <= 0))
            throw std::runtime_error(context + ": invalid spectrum range, bins or scale");
    } else if (detector.contains("spectrum")) {
        throw std::runtime_error(context + ": spectrum settings require the spectrum quantity");
    }
    if (detector.contains("conversion")) {
        const auto& conversion = detector.at("conversion");
        const std::set<std::string> geometries = {"AP","PA","LLAT","RLAT","ROT","ISO","WORST"};
        if (!conversion.is_object()) throw std::runtime_error(context + ": conversion must be an object");
        for (const auto& [key,value] : conversion.items())
            if (key != "standard" && key != "geometry") throw std::runtime_error(context + ": unknown conversion field: " + key);
        if (conversion.value("standard",std::string("ICRP-116")) != "ICRP-116" ||
            !geometries.count(conversion.value("geometry",std::string("WORST"))))
            throw std::runtime_error(context + ": invalid effective dose conversion");
        if (!seen.count("effective_dose"))
            throw std::runtime_error(context + ": conversion requires effective_dose quantity");
    }
    return detector;
}

}

Json SceneConverter::convert() {
    Json materials = Json::array(), bodies = Json::array();
    std::map<std::string,std::string> materialIds, bodyIds;
    std::map<std::string,Json> customDefinitions, detectors;
    std::set<std::string> extensions;
    auto addMaterial = [&](const std::string& material, const Json& metadata) {
        Json definition;
        if (material.rfind("G4_",0) == 0) {
            if (!std::regex_match(material,std::regex("G4_[A-Za-z0-9_,-]+")))
                throw std::runtime_error("Invalid NIST material name: " + material);
            definition = {{"nist",material},{"name",metadata.value("material_name",material)}};
        } else {
            definition = customDefinition(metadata.value("material_definition",Json::object()),material);
            if (customDefinitions.count(material) && customDefinitions.at(material) != definition)
                throw std::runtime_error(material + ": conflicting custom material definitions");
            customDefinitions[material] = definition;
        }
        if (!materialIds.count(material)) {
            std::string id;
            if (definition.contains("id")) {
                id = definition["id"].get<std::string>();
                if (!ids_.insert(id).second) throw std::runtime_error("Duplicate material id: " + id);
            } else {
                // A stable byte hash also keeps legacy non-Latin names distinct.
                std::uint64_t hash = 14695981039346656037ULL;
                bool ascii = true;
                for (unsigned char c : material) { hash = (hash ^ c) * 1099511628211ULL; if(c >= 128) ascii = false; }
                id = allocateId(ascii ? "mat_" + material : "mat_" + std::to_string(hash));
            }
            materialIds[material] = id; definition["id"] = id; materials.push_back(definition);
            if (definition.contains("extensions") && definition["extensions"].contains("JINR_gas")) extensions.insert("JINR_gas");
        }
        return materialIds.at(material);
    };
    const auto& settings = scene_.settings();
    const auto worldMaterial = addMaterial(settings.value("world_material",std::string("G4_AIR")),
        {{"material_name",settings.value("world_material_name",std::string("Воздух"))},
         {"material_definition",settings.value("world_material_definition",Json::object())}});
    for (const auto& body : scene_.bodies()) {
        const auto material = body.material.empty() ? defaultMaterial_ : body.material;
        if (material.empty()) throw std::runtime_error(body.id + ": no material assigned");
        addMaterial(material,body.metadata);
    }
    std::map<std::string,gp_Trsf> frames;
    std::map<std::string,std::string> parents;
    for (const auto& body : scene_.bodies()) {
        auto separator = body.id.find("::");
        bodyIds[body.id] = allocateId(separator == std::string::npos ? body.id : body.id.substr(separator+2));
        auto form = expression(body.object);
        frames[body.id] = form["type"] != "boolean" ? primitives_.at(body.object).localToWorld : gp_Trsf();
        // An idempotent Boolean expression may reuse its primitive child.
        if (form["type"] != "boolean" && !primitives_.count(body.object))
            throw std::runtime_error(body.id + ": missing primitive frame");
        parents[body.id] = body.metadata.contains("parent") && !body.metadata["parent"].is_null()
            ? body.metadata["parent"].get<std::string>() : std::string{};
    }
    for (const auto& [id,parent] : parents) {
        std::set<std::string> seen;
        auto current = id;
        while (!current.empty()) {
            if (!parents.count(current)) throw std::runtime_error(id + ": missing parent: " + current);
            if (!seen.insert(current).second) throw std::runtime_error(id + ": cyclic physical hierarchy");
            current = parents.at(current);
        }
    }
    bool hasDetectors = false;
    for (const auto& body : scene_.bodies()) {
        auto material = body.material.empty() ? defaultMaterial_ : body.material;
        if (material.empty()) throw std::runtime_error(body.id + ": no material assigned");
        Json form = expression(body.object);
        // Root placement belongs to body.transform, including reconstructed CSG.
        form.erase("transform");
        const auto parent = parents.at(body.id);
        const auto inverseParent = parent.empty() ? gp_Trsf() : frames.at(parent).Inverted();
        const auto relative = inverseParent.Multiplied(frames.at(body.id));
        const auto& shape = geometry_.shape(body.object);
        auto parentShape = BRepBuilderAPI_Transform(shape,inverseParent,true).Shape();
        Json record = {{"id",bodyIds.at(body.id)},{"name",body.id},
            {"parent",parent.empty() ? Json(nullptr) : Json(bodyIds.at(parent))},
            {"material",materialIds.at(material)},{"transform",transformJson(relative)},{"shape",form},
            {"verification",{{"cad_volume",GeometryStore::volume(shape)},{"bbox",GeometryStore::bounds(parentShape)}}}};
        if (body.metadata.contains("detector")) {
            auto detector = body.metadata["detector"];
            detector = scoringDefinition(detector,body.id,bodyIds.at(body.id));
            auto name = detector.value("name",bodyIds.at(body.id));
            if (detectors.count(name))
                throw std::runtime_error(name + ": conflicting detector definitions");
            detectors[name] = detector;
            record["extensions"]["JINR_detector"] = detector;
            hasDetectors = true;
        }
        bodies.push_back(record);
    }
    Json result = {{"format","jinr-mc-scene"},{"format_version","0.1"},{"min_reader_version","0.1"},
        {"source",{{"tool","CADGeometryConverter-recognizer"},{"tool_version","0.2.0"}}},
        {"units",{{"length","mm"},{"angle","deg"},{"density","g/cm3"}}},
        {"world",{{"material",worldMaterial},{"margin_percent",10}}},{"materials",materials},{"bodies",bodies}};
    if (hasDetectors) extensions.insert("JINR_detector");
    if (settings.contains("source_commands") && !settings["source_commands"].empty()) {
        const auto& commands = settings["source_commands"];
        if (!commands.is_array()) throw std::runtime_error("source_commands must be an array");
        for (const auto& command : commands)
            if (!command.is_string() || command.get<std::string>().find_first_not_of(" \t\r\n") == std::string::npos)
                throw std::runtime_error("source_commands must contain nonblank strings");
        result["extensions"]["JINR_source_macro"] = {{"commands",commands}};
        extensions.insert("JINR_source_macro");
    }
    if (settings.contains("scoring_grid") && !settings["scoring_grid"].is_null()) {
        const auto& source = settings.at("scoring_grid");
        const std::set<std::string> allowed = {"name","region","step_mm","quantities","particles","spectrum","conversion"};
        if (!source.is_object()) throw std::runtime_error("Scoring grid must be an object");
        for (const auto& [key,value] : source.items())
            if (!allowed.count(key)) throw std::runtime_error("Unknown scoring grid field: " + key);
        Json grid = scoringDefinition(source,"Scoring grid","ScoringGrid");
        grid["name"] = source.value("name",std::string("ScoringGrid"));
        if (grid.contains("region")) {
            auto& region = grid["region"];
            if (region == "world") {
                grid.erase("region"); // old FCStd: whole world is implicit in v1.3
            } else {
                if (!region.is_object()) throw std::runtime_error("Scoring grid region must be {center,size}");
                for (const auto& [key,value] : region.items())
                    if (key != "center" && key != "size") throw std::runtime_error("Unknown scoring region field: " + key);
                if (!region.contains("center")) region["center"] = {0,0,0};
                for (const auto& key : {"center","size"}) {
                    const auto& vector = region.at(key);
                    if (!vector.is_array() || vector.size() != 3) throw std::runtime_error("Scoring grid region needs three center/size values");
                    for (const auto& value : vector)
                        if (!value.is_number() || !std::isfinite(value.get<double>()) ||
                            (std::string(key)=="size" && value.get<double>()<=0))
                            throw std::runtime_error("Invalid scoring grid region coordinate or size");
                }
            }
        }
        const auto& step = source.at("step_mm");
        if (!step.is_array() || step.size() != 3) throw std::runtime_error("Scoring grid needs three step_mm values");
        for (const auto& value : step)
            if (!value.is_number() || !std::isfinite(value.get<double>()) || value.get<double>() <= 0)
                throw std::runtime_error("Scoring grid steps must be finite and positive (mm)");
        result["extensions"]["JINR_scoring"] = {{"grids",Json::array({grid})}};
        extensions.insert("JINR_scoring");
    }
    if (!extensions.empty()) result["extensions_used"] = extensions;
    return result;
}
void JsonWriter::write(const Json& scene,const fs::path& filename) {
    if(!filename.parent_path().empty()) fs::create_directories(filename.parent_path());
    const fs::path temporary=filename.string()+".tmp";
    try {
        std::ofstream stream(temporary);stream.exceptions(std::ios::failbit|std::ios::badbit);
        stream << scene.dump(2) << '\n';stream.close();fs::rename(temporary,filename);
    } catch(...) { fs::remove(temporary);throw; }
}
}
