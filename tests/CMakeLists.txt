set(PREPROCESSOR $<TARGET_FILE:cruciblecpp-preprocessor>)
set(TEST_GCC_VERSION "15" CACHE STRING "Target GCC major version for the test suite")
set(TEST_GCC_COMPILER "${CMAKE_CXX_COMPILER}" CACHE FILEPATH "Compiler used to compile .i output")
set(TEST_PREPROCESSOR_ARGS --gcc "${TEST_GCC_COMPILER}" -DTEST_GCC_VERSION=${TEST_GCC_VERSION})
set(TEST_COMPILER "${TEST_GCC_COMPILER}")
find_package(Python3 COMPONENTS Interpreter QUIET)
set(TEST_INCLUDE_DIR ${CMAKE_CURRENT_SOURCE_DIR}/test_include)
if(MSVC)
    set(TEST_COMPILE_FLAGS /std:c++20 /Zs)
else()
    set(TEST_COMPILE_FLAGS -std=c++20 -fsyntax-only)
endif()

# Every positive test must use this helper (or add a matching compile_* test)
# so the preprocessed .i is accepted by GCC, not merely produced by CrucibleCpp.
function(add_compile_case name input)
    set(output ${CMAKE_CURRENT_BINARY_DIR}/${name}.i)
    add_test(NAME preprocess_${name}
        COMMAND ${PREPROCESSOR} ${TEST_PREPROCESSOR_ARGS} -P -I ${TEST_INCLUDE_DIR} ${ARGN}
                ${CMAKE_CURRENT_SOURCE_DIR}/${input}
                -o ${output})
    add_test(NAME compile_${name}
        COMMAND ${TEST_COMPILER} ${TEST_COMPILE_FLAGS} ${output})
    set_tests_properties(compile_${name} PROPERTIES DEPENDS preprocess_${name})
endfunction()

# GCC's own implicit include directories, passed explicitly as -isystem.
set(GCC_IMPLICIT_INCLUDE_FLAGS)
if(TEST_GCC_VERSION STREQUAL "15")
    foreach(dir IN LISTS CMAKE_CXX_IMPLICIT_INCLUDE_DIRECTORIES)
        list(APPEND GCC_IMPLICIT_INCLUDE_FLAGS -isystem "${dir}")
    endforeach()
endif()

if(GCC13_COMPILER AND GCC14_COMPILER AND EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/multi_gcc/run_matrix.py)
    add_test(NAME multi_gcc_matrix
        COMMAND ${Python3_EXECUTABLE}
                ${CMAKE_CURRENT_SOURCE_DIR}/multi_gcc/run_matrix.py
                --preprocessor $<TARGET_FILE:cruciblecpp-preprocessor>
                --compiler 15=${CMAKE_CXX_COMPILER}
                --compiler 14=${GCC14_COMPILER}
                --compiler 13=${GCC13_COMPILER})
    set_tests_properties(multi_gcc_matrix PROPERTIES TIMEOUT 300)
endif()

add_executable(gcc_profile_test test_gcc_profile_model.cpp)
target_link_libraries(gcc_profile_test PRIVATE cpp_preproc)
add_test(NAME gcc_profile COMMAND gcc_profile_test)

add_executable(include_handler_test test_include_handler.cpp)
target_link_libraries(include_handler_test PRIVATE cpp_preproc)
add_test(NAME include_handler_cache COMMAND include_handler_test)

add_compile_case(simple test_simple.cpp)
add_compile_case(embed_base64 test_embed_base64.cpp)
add_compile_case(include_comment test_include_comment.cpp)
add_compile_case(include_guard test_include_guard.cpp)
add_test(NAME include_guard_skip
    COMMAND ${PREPROCESSOR} ${TEST_PREPROCESSOR_ARGS} -P --verbose
            -I ${TEST_INCLUDE_DIR}
            ${CMAKE_CURRENT_SOURCE_DIR}/test_include_guard.cpp
            -o ${CMAKE_CURRENT_BINARY_DIR}/include_guard_verbose.i)
set_tests_properties(include_guard_skip
    PROPERTIES PASS_REGULAR_EXPRESSION "skipped 2 guarded include")
add_compile_case(function_macro test_function_macro.cpp)
add_compile_case(conditional test_conditional.cpp)
add_compile_case(include test_include/main.h)
add_compile_case(pound_ops test_pound_ops.cpp)
add_compile_case(gcc_profile test_gcc_profile.cpp)
add_compile_case(gcc_has test_gcc_has.cpp)
add_compile_case(character_constants test_character_constants.cpp)
add_compile_case(redefinition test_redefinition.cpp)
add_compile_case(gcc_pragmas diagnostics/gcc_pragmas.cpp)
add_compile_case(trigraph test_trigraph.cpp -trigraphs)
add_compile_case(charset_latin1 test_charset_latin1.cpp
                 -finput-charset=ISO-8859-1)
add_compile_case(charset_gbk test_charset_gbk.cpp -finput-charset=GBK)
add_compile_case(charset_exec_gbk test_charset_exec_gbk.cpp
                 -fexec-charset=GBK)
add_compile_case(charset_unsigned test_charset_unsigned.cpp
                 -funsigned-char)

# -newyear prints one integer and ignores every other argument.
add_test(NAME newyear COMMAND ${PREPROCESSOR} ${TEST_PREPROCESSOR_ARGS} -newyear)
set_tests_properties(newyear PROPERTIES PASS_REGULAR_EXPRESSION "^[0-9]+")
add_test(NAME newyear_ignores_arguments
    COMMAND ${PREPROCESSOR} ${TEST_PREPROCESSOR_ARGS} -newyear --not-an-option missing.cpp -o missing.i)
set_tests_properties(newyear_ignores_arguments
    PROPERTIES PASS_REGULAR_EXPRESSION "^[0-9]+")
add_compile_case(standard_headers test_standard_headers.cpp ${GCC_IMPLICIT_INCLUDE_FLAGS})
add_compile_case(standard_headers_auto test_standard_headers.cpp)
add_compile_case(windows_header test_windows_header.cpp ${GCC_IMPLICIT_INCLUDE_FLAGS})

# GCC .gch files are ignored like g++ -E; this test also covers CMake PCH
# forced includes and the --pch diagnostics policy.
add_test(NAME pch_policy
    COMMAND ${CMAKE_COMMAND}
            -DPREPROCESSOR=$<TARGET_FILE:cruciblecpp-preprocessor>
            -DCXX=${TEST_COMPILER}
            -DSOURCE_DIR=${CMAKE_CURRENT_SOURCE_DIR}/pch
            -DBINARY_DIR=${CMAKE_CURRENT_BINARY_DIR}
            -P ${CMAKE_CURRENT_SOURCE_DIR}/test_pch.cmake)

add_executable(pch_corrupt_helper pch_corrupt_helper.cpp)
if(WIN32)
    target_link_libraries(pch_corrupt_helper PRIVATE shell32)
endif()
add_test(NAME pch_cache
    COMMAND ${CMAKE_COMMAND}
            -DPREPROCESSOR=$<TARGET_FILE:cruciblecpp-preprocessor>
            -DCXX=${TEST_COMPILER}
            -DCORRUPT_HELPER=$<TARGET_FILE:pch_corrupt_helper>
            -DSOURCE_DIR=${CMAKE_CURRENT_SOURCE_DIR}/pch
            -DBINARY_DIR=${CMAKE_CURRENT_BINARY_DIR}
            -P ${CMAKE_CURRENT_SOURCE_DIR}/test_pch_cache.cmake)
add_compile_case(angle_header_name test_angle_header_name.cpp
                 -I ${CMAKE_CURRENT_SOURCE_DIR})

# Verify multiple inputs and matching outputs.
set(MULTI_A ${CMAKE_CURRENT_BINARY_DIR}/multi_a.i)
set(MULTI_B ${CMAKE_CURRENT_BINARY_DIR}/multi_b.i)
set(MULTI_C ${CMAKE_CURRENT_BINARY_DIR}/multi_c.i)
add_test(NAME preprocess_multi
    COMMAND ${PREPROCESSOR} ${TEST_PREPROCESSOR_ARGS} -P
            ${CMAKE_CURRENT_SOURCE_DIR}/test_simple.cpp
            ${CMAKE_CURRENT_SOURCE_DIR}/test_function_macro.cpp
            ${CMAKE_CURRENT_SOURCE_DIR}/test_conditional.cpp
            -o ${MULTI_A} ${MULTI_B} ${MULTI_C})
add_test(NAME compile_multi_a
    COMMAND ${TEST_COMPILER} ${TEST_COMPILE_FLAGS} ${MULTI_A})
add_test(NAME compile_multi_b
    COMMAND ${TEST_COMPILER} ${TEST_COMPILE_FLAGS} ${MULTI_B})
add_test(NAME compile_multi_c
    COMMAND ${TEST_COMPILER} ${TEST_COMPILE_FLAGS} ${MULTI_C})
set_tests_properties(compile_multi_a compile_multi_b compile_multi_c
    PROPERTIES DEPENDS preprocess_multi)

# The parallel path must produce usable output with deterministic diagnostics.
set(MULTI_JOBS_A ${CMAKE_CURRENT_BINARY_DIR}/multi_jobs_a.i)
set(MULTI_JOBS_B ${CMAKE_CURRENT_BINARY_DIR}/multi_jobs_b.i)
set(MULTI_JOBS_C ${CMAKE_CURRENT_BINARY_DIR}/multi_jobs_c.i)
add_test(NAME preprocess_multi_jobs
    COMMAND ${PREPROCESSOR} ${TEST_PREPROCESSOR_ARGS} -P --jobs 2
            ${CMAKE_CURRENT_SOURCE_DIR}/test_simple.cpp
            ${CMAKE_CURRENT_SOURCE_DIR}/test_function_macro.cpp
            ${CMAKE_CURRENT_SOURCE_DIR}/test_conditional.cpp
            -o ${MULTI_JOBS_A} ${MULTI_JOBS_B} ${MULTI_JOBS_C})
add_test(NAME compile_multi_jobs_a
    COMMAND ${TEST_COMPILER} ${TEST_COMPILE_FLAGS} ${MULTI_JOBS_A})
add_test(NAME compile_multi_jobs_b
    COMMAND ${TEST_COMPILER} ${TEST_COMPILE_FLAGS} ${MULTI_JOBS_B})
add_test(NAME compile_multi_jobs_c
    COMMAND ${TEST_COMPILER} ${TEST_COMPILE_FLAGS} ${MULTI_JOBS_C})
set_tests_properties(compile_multi_jobs_a compile_multi_jobs_b
    compile_multi_jobs_c PROPERTIES DEPENDS preprocess_multi_jobs)

# Verify CMake/Ninja depfile generation for quoted and angled includes.
set(DEPFILE_OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/depfile.d)
add_test(NAME preprocess_depfile
    COMMAND ${PREPROCESSOR} ${TEST_PREPROCESSOR_ARGS} -P -I ${TEST_INCLUDE_DIR}
            -MD -MF ${DEPFILE_OUTPUT} -MT depfile.i
            ${CMAKE_CURRENT_SOURCE_DIR}/test_include/main.h
            -o ${CMAKE_CURRENT_BINARY_DIR}/depfile.i)
add_test(NAME check_depfile
    COMMAND ${CMAKE_COMMAND} -DDEPFILE=${DEPFILE_OUTPUT}
            -P ${CMAKE_CURRENT_SOURCE_DIR}/check_depfile.cmake)
set_tests_properties(check_depfile PROPERTIES DEPENDS preprocess_depfile)
add_test(NAME compile_depfile
    COMMAND ${TEST_COMPILER} ${TEST_COMPILE_FLAGS}
            ${CMAKE_CURRENT_BINARY_DIR}/depfile.i)
set_tests_properties(compile_depfile PROPERTIES DEPENDS preprocess_depfile)

# Verify that emitted line markers are accepted by the compiler.
set(LINE_MARKER_OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/line_markers.i)
add_test(NAME preprocess_line_markers
    COMMAND ${PREPROCESSOR} ${TEST_PREPROCESSOR_ARGS} -I ${TEST_INCLUDE_DIR}
            ${CMAKE_CURRENT_SOURCE_DIR}/test_simple.cpp
            -o ${LINE_MARKER_OUTPUT})
add_test(NAME compile_line_markers
    COMMAND ${TEST_COMPILER} ${TEST_COMPILE_FLAGS} ${LINE_MARKER_OUTPUT})
set_tests_properties(compile_line_markers
    PROPERTIES DEPENDS preprocess_line_markers)

# Verify that -C keeps comments and the result still compiles.
set(COMMENTS_OUTPUT ${CMAKE_CURRENT_BINARY_DIR}/comments.i)
add_test(NAME preprocess_comments
    COMMAND ${PREPROCESSOR} ${TEST_PREPROCESSOR_ARGS} -C -P -I ${TEST_INCLUDE_DIR}
            ${CMAKE_CURRENT_SOURCE_DIR}/test_simple.cpp
            -o ${COMMENTS_OUTPUT})
add_test(NAME compile_comments
    COMMAND ${TEST_COMPILER} ${TEST_COMPILE_FLAGS} ${COMMENTS_OUTPUT})
set_tests_properties(compile_comments
    PROPERTIES DEPENDS preprocess_comments)

function(add_negative_case name input)
    set(output ${CMAKE_CURRENT_BINARY_DIR}/negative_${name}.i)
    add_test(NAME negative_${name}
        COMMAND ${PREPROCESSOR} ${TEST_PREPROCESSOR_ARGS} -P ${ARGN}
                ${CMAKE_CURRENT_SOURCE_DIR}/negative/${input}
                -o ${output})
    set_tests_properties(negative_${name} PROPERTIES WILL_FAIL TRUE)
endfunction()

add_negative_case(unclosed_if unclosed_if.cpp)
add_negative_case(unterminated_macro unterminated_macro.cpp)
add_negative_case(missing_include missing_include.cpp)
add_negative_case(error_directive error_directive.cpp)
add_negative_case(unterminated_string unterminated_string.cpp -Werror)
add_negative_case(missing_angle_include missing_angle_include.cpp)
add_negative_case(nostdinc_angle nostdinc_angle.cpp -nostdinc)

set(GCC_TESTSUITE_DIR "" CACHE PATH
    "Optional GCC 15.2 testsuite g++.dg/cpp directory")
find_package(Python3 COMPONENTS Interpreter QUIET)
if(WIN32 AND Python3_Interpreter_FOUND AND GCC_TESTSUITE_DIR AND TEST_GCC_VERSION STREQUAL "15" AND EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/gcc_testsuite/run_gcc_tests.py)
    add_test(NAME gcc_testsuite_cpp
        COMMAND ${Python3_EXECUTABLE}
                ${CMAKE_CURRENT_SOURCE_DIR}/gcc_testsuite/run_gcc_tests.py
                --gcc ${TEST_COMPILER}
                --preprocessor $<TARGET_FILE:cruciblecpp-preprocessor>
                --testsuite ${GCC_TESTSUITE_DIR}
                --report ${CMAKE_CURRENT_BINARY_DIR}/gcc-testsuite-report.json)
    set_tests_properties(gcc_testsuite_cpp PROPERTIES TIMEOUT 600)
endif()
if(WIN32 AND Python3_Interpreter_FOUND AND EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/realworld/run_realworld.py AND EXISTS ${CMAKE_CURRENT_SOURCE_DIR}/differential/run_differential.py)
    add_test(NAME realworld_corpus
        COMMAND ${Python3_EXECUTABLE}
                ${CMAKE_CURRENT_SOURCE_DIR}/realworld/run_realworld.py
                --gcc ${TEST_COMPILER}
                --preprocessor $<TARGET_FILE:cruciblecpp-preprocessor>
                --preprocessor-arg=--gcc
                --preprocessor-arg=${TEST_COMPILER}
                --cache ${CMAKE_CURRENT_SOURCE_DIR}/corpus-cache
                --report ${CMAKE_CURRENT_BINARY_DIR}/realworld-report.json)
    set_tests_properties(realworld_corpus PROPERTIES TIMEOUT 900)
    add_test(NAME differential_corpus
        COMMAND ${Python3_EXECUTABLE}
                ${CMAKE_CURRENT_SOURCE_DIR}/differential/run_differential.py
                --gcc ${TEST_COMPILER}
                --preprocessor $<TARGET_FILE:cruciblecpp-preprocessor>
                --preprocessor-arg=--gcc
                --preprocessor-arg=${TEST_COMPILER}
                --corpus ${CMAKE_CURRENT_SOURCE_DIR}/differential/corpus
                --report ${CMAKE_CURRENT_BINARY_DIR}/differential-report.json)
    set_tests_properties(differential_corpus PROPERTIES TIMEOUT 900)
endif()

add_test(NAME diagnostics
    COMMAND ${CMAKE_COMMAND}
            -DPREPROCESSOR=$<TARGET_FILE:cruciblecpp-preprocessor>
            -DSOURCE_DIR=${CMAKE_CURRENT_SOURCE_DIR}
            -DBINARY_DIR=${CMAKE_CURRENT_BINARY_DIR}
            -P ${CMAKE_CURRENT_SOURCE_DIR}/test_diagnostics.cmake)

add_test(NAME char_edge_values
    COMMAND ${CMAKE_COMMAND}
            -DPREPROCESSOR=$<TARGET_FILE:cruciblecpp-preprocessor>
            -DSOURCE_DIR=${CMAKE_CURRENT_SOURCE_DIR}
            -DBINARY_DIR=${CMAKE_CURRENT_BINARY_DIR}
            -P ${CMAKE_CURRENT_SOURCE_DIR}/test_char_edges.cmake)
