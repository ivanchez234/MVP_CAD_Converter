#include "recognizer/SceneConverter.hpp"
#include <Standard_Failure.hxx>
#include <iostream>

int main(int argc,char** argv) 
{
    namespace fs=std::filesystem;
    fs::path input=fs::path(RECOGNIZER_ADDON_DIR)/"exchange/scene.json";
    fs::path output=fs::path(RECOGNIZER_ADDON_DIR)/"geant4_scene.json";
    std::string material;
    fs::path plan;

    try 
    {
        for(int i=1;i<argc;++i) 
        {
            std::string arg=argv[i];
            if(arg=="--help") 
            {
                std::cout << "recognizer [--input exchange/scene.json] [--output geant4_scene.json] [--default-material G4_Al] [--decomposition-plan plan.json]\n";
                return 0;
            }
            if(i+1>=argc) throw std::runtime_error("Missing value for "+arg);
            if(arg=="--input") 
            {
                input=argv[++i];
            } 
            else if(arg=="--output") 
            {
                output=argv[++i];
            }
            else if(arg=="--decomposition-plan")
            {
                plan=argv[++i];
            }
            else if(arg=="--default-material") 
            {
                material=argv[++i];
            }
            else throw std::runtime_error("Unknown option: "+arg);
        }
        if (!plan.empty()) {
            if (fs::weakly_canonical(input) == fs::weakly_canonical(plan) ||
                fs::weakly_canonical(output) == fs::weakly_canonical(plan))
                throw std::runtime_error("Decomposition plan must differ from input and output");
            recognizer::SceneReader reader(input);
            recognizer::JsonWriter::write(recognizer::DecompositionPlanner().inspect(reader),plan);
            return 0;
        }
        if(fs::weakly_canonical(input)==fs::weakly_canonical(output)) throw std::runtime_error("Input and output paths must differ");
        // Never leave a previous successful scene looking like the current result.
        fs::remove(output);
        recognizer::SceneReader reader(input);
        recognizer::SceneConverter converter(reader,material);
        auto scene=converter.convert();
        recognizer::JsonWriter::write(scene,output);
        std::cout << "Created " << output << "; bodies=" << scene["bodies"].size() << '\n';
        return 0;
    } 
    catch(const recognizer::RecognitionError& error) 
    {
        std::cerr << "Recognition error: " << error.what() << '\n';return 3;
    } 
    catch(const Standard_Failure& error)
    {
        std::cerr << "OpenCASCADE error: " << error.GetMessageString() << '\n';return 2;
    } 
    catch(const std::exception& error)
    {
        std::cerr << "Recognizer error: " << error.what() << '\n';return 1;
    }
}
