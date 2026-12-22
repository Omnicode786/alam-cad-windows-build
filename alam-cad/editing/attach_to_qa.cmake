# SPDX-License-Identifier: GPL-3.0-or-later
# Opt in at configure time; only adds this scenario to the existing KiCad QA binary.
include_guard(GLOBAL)
function(alam_attach_edit_rehearsal)
    if(NOT TARGET qa_pcbnew)
        message(FATAL_ERROR "ALAM edit rehearsal requires the qa_pcbnew target; enable KICAD_BUILD_QA_TESTS.")
    endif()
    target_sources(qa_pcbnew PRIVATE "${CMAKE_SOURCE_DIR}/alam-cad/editing/test_native_rehearsal.cpp")
    set_source_files_properties("${CMAKE_SOURCE_DIR}/alam-cad/editing/test_native_rehearsal.cpp"
        TARGET_DIRECTORY qa_pcbnew PROPERTIES COMPILE_DEFINITIONS
        "ALAM_EDIT_BASIC_PCB_FIXTURE=\"${CMAKE_SOURCE_DIR}/qa/data/cli/basic_test/basic_test.kicad_pcb\"")
endfunction()
if(TARGET qa_pcbnew)
    alam_attach_edit_rehearsal()
else()
    # Also support the previous opt-in top-level include on external QA build hosts.
    cmake_language(DEFER CALL alam_attach_edit_rehearsal)
endif()
