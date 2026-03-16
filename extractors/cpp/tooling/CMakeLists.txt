cmake_minimum_required(VERSION 3.20)
project(code_rag_cpp_observer LANGUAGES C CXX)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

option(CODE_RAG_ENABLE_LIBTOOLING "Enable real Clang libTooling integration" OFF)

add_executable(code_rag_cpp_observer code_rag_cpp_observer.cpp)

if(CODE_RAG_ENABLE_LIBTOOLING)
  find_package(LLVM REQUIRED CONFIG)
  find_package(Clang REQUIRED CONFIG)
  target_compile_definitions(code_rag_cpp_observer PRIVATE CODE_RAG_CPP_TOOLING_WITH_LIBTOOLING=1)
  target_include_directories(code_rag_cpp_observer PRIVATE ${LLVM_INCLUDE_DIRS} ${CLANG_INCLUDE_DIRS})
  target_compile_definitions(code_rag_cpp_observer PRIVATE ${LLVM_DEFINITIONS})

  if(TARGET clang-cpp)
    target_link_libraries(code_rag_cpp_observer PRIVATE clang-cpp)
  elseif(TARGET libclang-cpp)
    target_link_libraries(code_rag_cpp_observer PRIVATE libclang-cpp)
  else()
    target_link_libraries(code_rag_cpp_observer PRIVATE
      clangTooling
      clangToolingCore
      clangFrontend
      clangFrontendTool
      clangAST
      clangASTMatchers
      clangBasic
      clangLex
      clangParse
      clangSerialization
      clangDriver
    )
  endif()

  if(TARGET LLVM)
    target_link_libraries(code_rag_cpp_observer PRIVATE LLVM)
  elseif(TARGET LLVMCore)
    target_link_libraries(code_rag_cpp_observer PRIVATE LLVMCore LLVMSupport)
  endif()
endif()
