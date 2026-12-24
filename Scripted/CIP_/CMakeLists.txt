#-----------------------------------------------------------------------------
set(MODULE_NAME CIP_)

#-----------------------------------------------------------------------------
set(MODULE_PYTHON_SCRIPTS
  ${MODULE_NAME}.py
  CIP/__init__.py
  CIP/logic/__init__.py
  CIP/logic/EventsTrigger.py
  CIP/logic/file_conventions.py
  CIP/logic/lung_splitter.py
  CIP/logic/geometry_topology_data.py
  CIP/logic/rulers.py
  CIP/logic/SlicerUtil.py
  CIP/logic/timer.py
  CIP/logic/Util.py
  CIP/ui/__init__.py
  CIP/ui/CaseReportsWidget.py
  CIP/ui/CollapsibleMultilineText.py
  CIP/ui/LabelmapSegmentEditor.py
  CIP/ui/MIPViewerWidget.py
  CIP/ui/PdfReporter.py
  CIP/ui/PreProcessingWidget.py
  )

set(MODULE_PYTHON_RESOURCES
  CIP/ui/Resources/Icons/ACIL.png
  CIP/ui/Resources/Icons/ACIL_Blank.png
  CIP/ui/Resources/Icons/Load.png
  CIP/ui/Resources/Icons/Reload.png
  CIP/ui/Resources/Icons/Save.png
  CIP/ui/Resources/Icons/SaveAll.png
  CIP/ui/Resources/Icons/WelcomeFiducialWithArrow-Original.png
  CIP/ui/Resources/Icons/analyze.png
  CIP/ui/Resources/Icons/axial.png
  CIP/ui/Resources/Icons/coronal.png
  CIP/ui/Resources/Icons/delete.png
  CIP/ui/Resources/Icons/export-csv.png
  CIP/ui/Resources/Icons/move_down.png
  CIP/ui/Resources/Icons/move_up.png
  CIP/ui/Resources/Icons/next.png
  CIP/ui/Resources/Icons/open_file.png
  CIP/ui/Resources/Icons/plus.png
  CIP/ui/Resources/Icons/previous.png
  CIP/ui/Resources/Icons/print.png
  CIP/ui/Resources/Icons/recycle.png
  CIP/ui/Resources/Icons/ruler.png
  CIP/ui/Resources/Icons/rulers.png
  CIP/ui/Resources/Icons/search.png
  CIP/ui/Resources/Icons/sagittal.png
  CIP/ui/Resources/Icons/scale.png
  CIP/ui/Resources/Icons/shortcut.png
  CIP/ui/Resources/Icons/upload.png
  CIP/ui/Resources/Icons/zoom_in.png
  CIP/ui/Resources/Icons/zoom_out.png
  CIP/ui/Resources/StructuresColorMap.ctbl
  CIP/ui/Resources/chest_region_colors.ctbl
  CIP/ui/Resources/chest_type_colors.ctbl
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
