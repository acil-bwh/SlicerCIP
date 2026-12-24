
set(proj CIP)

# Set dependency list
set(${proj}_DEPENDS
  ""
  )

# Include dependent projects if any
ExternalProject_Include_Dependencies(${proj} PROJECT_VAR proj)

if(${SUPERBUILD_TOPLEVEL_PROJECT}_USE_SYSTEM_${proj})
  message(FATAL_ERROR "Enabling ${SUPERBUILD_TOPLEVEL_PROJECT}_USE_SYSTEM_${proj} is not supported !")
endif()

# Sanity checks
if(DEFINED CIP_DIR AND NOT EXISTS ${CIP_DIR})
  message(FATAL_ERROR "CIP_DIR [${CIP_DIR}] variable is defined but corresponds to nonexistent directory")
endif()

if(NOT DEFINED ${proj}_DIR AND NOT ${SUPERBUILD_TOPLEVEL_PROJECT}_USE_SYSTEM_${proj})

  ExternalProject_SetIfNotDefined(
    ${EXTENSION_NAME}_${proj}_GIT_REPOSITORY
    "https://github.com/Slicer/ChestImagingPlatform.git"
    QUIET
    )

  # CIP is pinned to a commit on purpose. It provides the command line modules (lung and lobe
  # segmentation, parenchyma phenotypes, particles...) and the airway wall solver, so a different
  # revision can change the measurements that this extension reports, and nothing in the version of
  # the extension would tell.
  #
  # To move the pin:
  #  1. Try the new revision without editing this file:
  #       cmake -DChest_Imaging_Platform_CIP_GIT_TAG:STRING=<hash or branch> ...
  #  2. Compare the results of the command line modules between the old and the new revision.
  #  3. Write the full hash here, never a branch, in a commit that says which results changed.
  #
  # Current pin: head of develop on 2026-11-03, the revision that builds with Slicer 5.12.
  ExternalProject_SetIfNotDefined(
    ${EXTENSION_NAME}_${proj}_GIT_TAG
    "a28e810208aff3f8119d3851ae1d97880bae5965"
    )

  set(EP_SOURCE_DIR ${CMAKE_BINARY_DIR}/${proj})
  set(EP_BINARY_DIR ${CMAKE_BINARY_DIR}/${proj}-build)

  set(${proj}_OPTIONAL_CMAKE_CACHE_ARGS)
  if(APPLE)
    # From the directory of the command line modules to the libraries of Slicer
    list(APPEND ${proj}_OPTIONAL_CMAKE_CACHE_ARGS
      -DSlicerExecutionModel_DEFAULT_CLI_EXECUTABLE_LINK_FLAGS:STRING=-Wl,-rpath,@loader_path/../../../../../
      )
  endif()

  ExternalProject_Add(${proj}
    ${${proj}_EP_ARGS}
    GIT_REPOSITORY "${${EXTENSION_NAME}_${proj}_GIT_REPOSITORY}"
    GIT_TAG "${${EXTENSION_NAME}_${proj}_GIT_TAG}"
    SOURCE_DIR ${EP_SOURCE_DIR}
    BINARY_DIR ${EP_BINARY_DIR}
    CMAKE_CACHE_ARGS
      # Compiler settings
      -DCMAKE_C_COMPILER:FILEPATH=${CMAKE_C_COMPILER}
      -DCMAKE_C_FLAGS:STRING=${ep_common_c_flags}
      -DCMAKE_CXX_COMPILER:FILEPATH=${CMAKE_CXX_COMPILER}
      -DCMAKE_CXX_FLAGS:STRING=${ep_common_cxx_flags}
      -DCMAKE_CXX_STANDARD:STRING=${CMAKE_CXX_STANDARD}
      -DCMAKE_CXX_STANDARD_REQUIRED:BOOL=${CMAKE_CXX_STANDARD_REQUIRED}
      -DCMAKE_CXX_EXTENSIONS:BOOL=${CMAKE_CXX_EXTENSIONS}
      # CIP still asks for CMake 2.6 in some directories, which CMake 4 rejects without this
      -DCMAKE_POLICY_VERSION_MINIMUM:STRING=3.5
      # Options
      -DCIP_SUPERBUILD:BOOL=OFF
      -DCIP_INTEGRATE_WITH_SLICER:BOOL=ON
      -DBUILD_ComputeAirwayWallFromParticles:BOOL=OFF # It needs ITKVtkGlue
      -DUSE_CYTHON:BOOL=OFF
      -DCIP_BUILD_TESTING_PYTHON:BOOL=OFF
      -DBUILD_TESTING:BOOL=OFF
      # Dependencies
      -DITK_DIR:PATH=${ITK_DIR}
      -DVTK_DIR:PATH=${VTK_DIR}
      -DTeem_DIR:PATH=${Teem_DIR}
      -DSlicerExecutionModel_DIR:PATH=${SlicerExecutionModel_DIR}
      -DPYTHON_EXECUTABLE:FILEPATH=${PYTHON_EXECUTABLE} # To parse the chest conventions
      # Output directories of the command line modules
      -DCIP_CLI_LIBRARY_OUTPUT_DIRECTORY:PATH=${CMAKE_BINARY_DIR}/${EXTENSION_BUILD_SUBDIRECTORY}/${Slicer_CLIMODULES_LIB_DIR}
      -DCIP_CLI_RUNTIME_OUTPUT_DIRECTORY:PATH=${CMAKE_BINARY_DIR}/${EXTENSION_BUILD_SUBDIRECTORY}/${Slicer_CLIMODULES_BIN_DIR}
      # Install directories of the command line modules
      -DCIP_CLI_INSTALL_LIBRARY_DESTINATION:PATH=${Slicer_INSTALL_CLIMODULES_LIB_DIR}
      -DCIP_CLI_INSTALL_ARCHIVE_DESTINATION:PATH=${Slicer_INSTALL_CLIMODULES_LIB_DIR}
      -DCIP_CLI_INSTALL_RUNTIME_DESTINATION:PATH=${Slicer_INSTALL_CLIMODULES_BIN_DIR}
      ${${proj}_OPTIONAL_CMAKE_CACHE_ARGS}
    INSTALL_COMMAND ""
    DEPENDS
      ${${proj}_DEPENDS}
    )
  set(${proj}_DIR ${EP_BINARY_DIR})

else()
  ExternalProject_Add_Empty(${proj} DEPENDS ${${proj}_DEPENDS})
endif()

mark_as_superbuild(${proj}_DIR:PATH)
