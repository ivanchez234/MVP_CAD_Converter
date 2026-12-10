cmake_minimum_required(VERSION 3.23)
project(CADGeometryRecognizer VERSION 0.1.0 LANGUAGES CXX)
find_package(OpenCASCADE CONFIG REQUIRED)
find_package(nlohmann_json CONFIG REQUIRED)
add_library(recognizer_core
    src/Scene.cpp
    src/Geometry.cpp
    src/PrimitiveRecognizer.cpp
    src/CsgRecognizer.cpp
    src/SceneConverter.cpp)
target_include_directories(recognizer_core PUBLIC include)
target_compile_features(recognizer_core PUBLIC cxx_std_17)
target_link_libraries(recognizer_core PUBLIC nlohmann_json::nlohmann_json TKPrim TKBO TKTopAlgo TKBRep TKGeomBase TKMath)
target_compile_options(recognizer_core PRIVATE $<$<CXX_COMPILER_ID:GNU,Clang>:-Wall;-Wextra;-Wpedantic>)
add_executable(recognizer main.cpp)
set_target_properties(recognizer PROPERTIES
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}"
    RUNTIME_OUTPUT_DIRECTORY_RELEASE "${CMAKE_BINARY_DIR}")
target_link_libraries(recognizer PRIVATE recognizer_core)
get_filename_component(ADDON_DIR "${CMAKE_CURRENT_SOURCE_DIR}/.." ABSOLUTE)
target_compile_definitions(recognizer PRIVATE RECOGNIZER_ADDON_DIR="${ADDON_DIR}")
