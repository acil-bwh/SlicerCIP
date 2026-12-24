
include(SlicerMacroBuildScriptedModule)

set(modules
  CIP_
  CIP_AVRatio
  CIP_InteractiveLobeSegmentation
  CIP_ParenchymaAnalysis
  # The panel cannot be built: it needs the old Editor module, which Slicer 5 replaced with the Segment Editor
  #CIP_BodyComposition
  CIP_CalciumScoring
  CIP_LesionModel
  CIP_MIPViewer
  CIP_PAARatio
  CIP_PointsLabelling
  CIP_ParenchymaSubtypeTraining
  # The panel cannot be built: it needs the old Editor module, like CIP_BodyComposition
  #CIP_ParenchymaSubtypeTrainingLabelling
  # They observe a Markups event that Slicer 5 removed and fail as soon as a volume is loaded.
  # The areas computed by the optimized version have to be checked before anybody uses it.
  #CIP_TracheaStentPlanning
  #CIP_TracheaStentPlanningOptimized
  CIP_RVLVRatio
  CIP_Calibration
  )

foreach (module ${modules})
  add_subdirectory(${module})
endforeach()
