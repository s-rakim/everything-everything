# The optional on-device model: llama.cpp plus a small JNI bridge (vtllm.cpp).
# Built by build.py for each phone CPU; see android/app/build.gradle.kts.
cmake_minimum_required(VERSION 3.22)
project(vtllm C CXX)

set(LLAMA_DIR "" CACHE PATH "llama.cpp source")
set(VTLLM_NAME "vtllm" CACHE STRING "library name")

set(BUILD_SHARED_LIBS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_COMMON OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TESTS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_TOOLS OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_EXAMPLES OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_SERVER OFF CACHE BOOL "" FORCE)
set(LLAMA_BUILD_APP OFF CACHE BOOL "" FORCE)
set(LLAMA_OPENSSL OFF CACHE BOOL "" FORCE)
set(LLAMA_CURL OFF CACHE BOOL "" FORCE)
set(GGML_OPENMP OFF CACHE BOOL "" FORCE)
set(GGML_NATIVE OFF CACHE BOOL "" FORCE)

add_subdirectory(${LLAMA_DIR} llama EXCLUDE_FROM_ALL)

add_library(vtllm SHARED vtllm.cpp)
target_link_libraries(vtllm PRIVATE llama log)
set_target_properties(vtllm PROPERTIES OUTPUT_NAME ${VTLLM_NAME})
# small, and ready for phones with 16 KB memory pages
target_link_options(vtllm PRIVATE -Wl,--gc-sections -Wl,-z,max-page-size=16384 -s)
