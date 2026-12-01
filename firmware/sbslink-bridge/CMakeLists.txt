cmake_minimum_required(VERSION 3.16)

# Firmware version (reported by PING as FW=... and in the boot banner), SemVer:
#   version.txt, if present (written by CI: "0.3.0" for a release tag, "0.3.0+<commit>" otherwise)
#   else <host version>+<commit>[.dirty], so local builds identify their source exactly.
# The version number itself has one source: host/sbslink/__init__.py (__version__).
if(NOT EXISTS "${CMAKE_CURRENT_LIST_DIR}/version.txt")
    file(READ "${CMAKE_CURRENT_LIST_DIR}/../../host/sbslink/__init__.py" _init)
    string(REGEX MATCH "__version__ = \"([0-9]+\\.[0-9]+\\.[0-9]+)\"" _m "${_init}")
    set(_ver "${CMAKE_MATCH_1}")
    execute_process(COMMAND git rev-parse --short=7 HEAD
                    WORKING_DIRECTORY "${CMAKE_CURRENT_LIST_DIR}"
                    OUTPUT_VARIABLE _sha OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
    execute_process(COMMAND git status --porcelain --untracked-files=no
                    WORKING_DIRECTORY "${CMAKE_CURRENT_LIST_DIR}"
                    OUTPUT_VARIABLE _dirty OUTPUT_STRIP_TRAILING_WHITESPACE ERROR_QUIET)
    if(_sha)
        set(PROJECT_VER "${_ver}+${_sha}")
        if(_dirty)
            set(PROJECT_VER "${PROJECT_VER}.dirty")
        endif()
    else()
        set(PROJECT_VER "${_ver}")
    endif()
endif()

include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(sbslink_bridge)
