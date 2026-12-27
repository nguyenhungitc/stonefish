# The referee of chaotic jieqi (docs/rules.md): chaotic_referee, and chaotic_rules for tools/chaotic/referee.py.
add_library(chaotic_referee STATIC chaotic/position.cpp chaotic/chase.cpp chaotic/game.cpp)
target_compile_features(chaotic_referee PUBLIC cxx_std_20)
target_include_directories(chaotic_referee PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
set_target_properties(chaotic_referee PROPERTIES CXX_EXTENSIONS OFF POSITION_INDEPENDENT_CODE ON)
add_library(chaotic_rules SHARED chaotic/c_api.cpp)
target_link_libraries(chaotic_rules PRIVATE chaotic_referee)
target_compile_definitions(chaotic_rules PRIVATE CHAOTIC_BUILD_DLL)
set_target_properties(chaotic_rules PROPERTIES
    CXX_EXTENSIONS OFF
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/lib"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin")
foreach(target chaotic_referee chaotic_rules)
    if(MSVC)
        target_compile_options(${target} PRIVATE /W4 /permissive-)
    else()
        target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow)
    endif()
    if(CHAOTIC_REFEREE_SANITIZE AND NOT MSVC)
        target_compile_options(${target} PUBLIC -fsanitize=address,undefined -fno-omit-frame-pointer)
        target_link_options(${target} PUBLIC -fsanitize=address,undefined)
    endif()
endforeach()
