#-----------------------------------------------------------------------------
set(MODULE_NAME CIP_LesionModel)

#-----------------------------------------------------------------------------
set(MODULE_PYTHON_SCRIPTS
  ${MODULE_NAME}.py
  FeatureExtractionLib/__init__.py
  FeatureExtractionLib/FirstOrderStatistics.py
  FeatureExtractionLib/GeometricalMeasures.py
  FeatureExtractionLib/MorphologyStatistics.py
  FeatureExtractionLib/ParenchymalVolume.py
  FeatureExtractionLib/RenyiDimensions.py
  FeatureExtractionLib/TextureGLCM.py
  FeatureExtractionLib/TextureGLRL.py
  FeatureWidgetHelperLib/__init__.py
  FeatureWidgetHelperLib/FeatureDescriptionLabel.py
  FeatureWidgetHelperLib/FeatureExtractionLogic.py
  FeatureWidgetHelperLib/FeatureWidgets.py
  )

set(MODULE_PYTHON_RESOURCES
  Resources/Icons/${MODULE_NAME}.png
  )

#-----------------------------------------------------------------------------
slicerMacroBuildScriptedModule(
  NAME ${MODULE_NAME}
  SCRIPTS ${MODULE_PYTHON_SCRIPTS}
  RESOURCES ${MODULE_PYTHON_RESOURCES}
  WITH_GENERIC_TESTS
  )

#-----------------------------------------------------------------------------
if(BUILD_TESTING)

  # Register the unittest subclass in the main script as a ctest.
  # Note that the test will also be available at runtime.
  slicer_add_python_unittest(SCRIPT ${MODULE_NAME}.py)
endif()
