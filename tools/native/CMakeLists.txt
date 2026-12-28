# The referee of chaotic jieqi (docs/rules.md): stonefish_referee, and stonefish_rules for tools/stonefish/referee.py.
add_library(stonefish_referee STATIC stonefish/position.cpp stonefish/chase.cpp stonefish/game.cpp)
target_compile_features(stonefish_referee PUBLIC cxx_std_20)
target_include_directories(stonefish_referee PUBLIC ${CMAKE_CURRENT_SOURCE_DIR}/include)
set_target_properties(stonefish_referee PROPERTIES CXX_EXTENSIONS OFF POSITION_INDEPENDENT_CODE ON)
add_library(stonefish_rules SHARED stonefish/c_api.cpp)
target_link_libraries(stonefish_rules PRIVATE stonefish_referee)
target_compile_definitions(stonefish_rules PRIVATE STONEFISH_BUILD_DLL)
set_target_properties(stonefish_rules PROPERTIES
    CXX_EXTENSIONS OFF
    LIBRARY_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/lib"
    RUNTIME_OUTPUT_DIRECTORY "${CMAKE_BINARY_DIR}/bin")
foreach(target stonefish_referee stonefish_rules)
    if(MSVC)
        target_compile_options(${target} PRIVATE /W4 /permissive-)
    else()
        target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic -Wconversion -Wshadow)
    endif()
    if(STONEFISH_REFEREE_SANITIZE AND NOT MSVC)
        target_compile_options(${target} PUBLIC -fsanitize=address,undefined -fno-omit-frame-pointer)
        target_link_options(${target} PUBLIC -fsanitize=address,undefined)
    endif()
endforeach()
