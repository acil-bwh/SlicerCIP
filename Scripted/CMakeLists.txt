
include(SlicerMacroBuildScriptedModule)

set(modules
  CIP_
  CIP_AVRatio
  CIP_InteractiveLobeSegmentation
  CIP_ParenchymaAnalysis
  CIP_BodyComposition
  CIP_CalciumScoring
  CIP_LesionModel
  CIP_MIPViewer
  CIP_PAARatio
  CIP_PointsLabelling
  # It imports CIP_PointsLabelling
  CIP_ParenchymaSubtypeTraining
  # It imports CIP_ParenchymaSubtypeTraining
  CIP_ParenchymaSubtypeTrainingLabelling
  # Not ported to Slicer 5. Both observe a Markups event that does not exist any more, so they fail as soon as there is a volume in
  # the scene. After that error there are others that are not displayed: the measurements are not updated when a point is moved, and the
  # areas (and the radii) of the optimized version are wrong. They have to be checked with a phantom before anybody uses these modules
  #CIP_TracheaStentPlanning
  #CIP_TracheaStentPlanningOptimized
  CIP_RibAnalysis
  CIP_RVLVRatio
  CIP_Calibration
  )

foreach (module ${modules})
  add_subdirectory(${module})
endforeach()
