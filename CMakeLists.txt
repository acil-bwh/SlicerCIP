cmake_minimum_required(VERSION 3.28.0...3.28.0 FATAL_ERROR)

# The project must have the name of the extension: Slicer takes EXTENSION_NAME from it, and the
# Extensions Index requires that it matches the name of the description file.
project(Chest_Imaging_Platform)

#-----------------------------------------------------------------------------
# Extension meta-information
# (the category and the tier are read from Chest_Imaging_Platform.json in the Extensions Index)
set(EXTENSION_HOMEPAGE "https://chestimagingplatform.org/")
set(EXTENSION_CONTRIBUTORS "Applied Chest Imaging Laboratory, Brigham and Women's Hospital")
set(EXTENSION_DESCRIPTION "Chest Imaging Platform is an extension for quantitative CT imaging biomarkers for lung diseases. This work is funded by the National Heart, Lung, And Blood Institute of the National Institutes of Health under Award Number R01HL116931. The content is solely the responsibility of the authors and does not necessarily represent the official views of the National Institutes of Health.")
set(EXTENSION_ICONURL "https://raw.githubusercontent.com/acil-bwh/SlicerCIP/develop/Resources/SlicerCIPLogo.png")
set(EXTENSION_SCREENSHOTURLS "https://raw.githubusercontent.com/acil-bwh/SlicerCIP/develop/Resources/Screenshot1.png https://raw.githubusercontent.com/acil-bwh/SlicerCIP/develop/Resources/Screenshot2.png")
set(EXTENSION_DEPENDS "NA") # Specified as a list or "NA" if no dependencies
set(EXTENSION_BUILD_SUBDIRECTORY inner-build)

set(SUPERBUILD_TOPLEVEL_PROJECT inner)

#-----------------------------------------------------------------------------
# Extension dependencies
# Slicer imposes its own compilers and C++ standard (C++17 in Slicer 5.12). Do not set
# CMAKE_CXX_STANDARD before this call: a value different from the one of Slicer is an error.
find_package(Slicer REQUIRED)
include(${Slicer_USE_FILE})
mark_as_superbuild(Slicer_DIR)

find_package(Git REQUIRED)
mark_as_superbuild(GIT_EXECUTABLE)

#-----------------------------------------------------------------------------
# SuperBuild setup
option(${EXTENSION_NAME}_SUPERBUILD "Build ${EXTENSION_NAME} and the projects it depends on." ON)
mark_as_advanced(${EXTENSION_NAME}_SUPERBUILD)
if(${EXTENSION_NAME}_SUPERBUILD)
  include("${CMAKE_CURRENT_SOURCE_DIR}/SuperBuild.cmake")
  return()
endif()

#-----------------------------------------------------------------------------
# Chest Imaging Platform libraries. CIP_LIBRARIES lists CIPCommon, CIPUtilities and CIPIO.
find_package(CIP REQUIRED)
include(${CIP_USE_FILE})

if(WIN32)
  add_definitions(-DUSE_STATIC_CIP_LIBS)
endif()

#-----------------------------------------------------------------------------
set(CTK_COMPILE_PYTHON_SCRIPTS_GLOBAL_TARGET_NAME "SlicerCIP")

#-----------------------------------------------------------------------------
# Extension modules
add_subdirectory(Scripted)
add_subdirectory(Loadable)

#-----------------------------------------------------------------------------
ctkFunctionAddCompilePythonScriptTargets(
  ${CTK_COMPILE_PYTHON_SCRIPTS_GLOBAL_TARGET_NAME})

#-----------------------------------------------------------------------------
# CIP brings the command line modules of the extension. It has to be installed first.
set(EXTENSION_CPACK_INSTALL_CMAKE_PROJECTS)
list(APPEND EXTENSION_CPACK_INSTALL_CMAKE_PROJECTS "${CIP_DIR};CIP;RuntimeLibraries;/")
list(APPEND EXTENSION_CPACK_INSTALL_CMAKE_PROJECTS "${CIP_DIR};CIP;Runtime;/")
set(${EXTENSION_NAME}_CPACK_INSTALL_CMAKE_PROJECTS "${EXTENSION_CPACK_INSTALL_CMAKE_PROJECTS}" CACHE STRING "List of external projects to install" FORCE)

#-----------------------------------------------------------------------------
list(APPEND CPACK_INSTALL_CMAKE_PROJECTS "${${EXTENSION_NAME}_CPACK_INSTALL_CMAKE_PROJECTS}")
list(APPEND CPACK_INSTALL_CMAKE_PROJECTS "${CMAKE_BINARY_DIR};${EXTENSION_NAME};ALL;/")
include(${Slicer_EXTENSION_GENERATE_CONFIG})
include(${Slicer_EXTENSION_CPACK})
