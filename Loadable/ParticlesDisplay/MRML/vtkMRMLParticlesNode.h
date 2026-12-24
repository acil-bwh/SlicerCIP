/*=auto=========================================================================

  Portions (c) Copyright 2005 Brigham and Women's Hospital (BWH) All Rights Reserved.

  See COPYRIGHT.txt
  or http://www.slicer.org/copyright/copyright.txt for details.

  Program:   3D Slicer
  Module:    $RCSfile: vtkMRMLParticlesNode.h,v $
  Date:      $Date: 2006/03/19 17:12:28 $
  Version:   $Revision: 1.6 $

=========================================================================auto=*/
/// vtkMRMLParticlesNode - MRML node to represent the particles that sample a chest structure (airways, vessels or
/// fissures).
///
/// The particles are the points of a vtkPolyData. The point data has scalar arrays (scale, strength, ChestRegion,
/// ChestType...) and the eigenvectors of the Hessian (hevec0, hevec1, hevec2).
/// Visualization parameters for these nodes are controlled by the vtkMRMLParticlesDisplayNode class.
//

#ifndef __vtkMRMLParticlesNode_h
#define __vtkMRMLParticlesNode_h

#include "vtkMRMLModelNode.h"

#include "vtkSlicerParticlesDisplayModuleMRMLExport.h"

// STD includes
#include <string>
#include <vector>

class vtkMRMLParticlesDisplayNode;

class VTK_SLICER_PARTICLESDISPLAY_MODULE_MRML_EXPORT vtkMRMLParticlesNode : public vtkMRMLModelNode
{
public:
  static vtkMRMLParticlesNode *New();
  vtkTypeMacro(vtkMRMLParticlesNode,vtkMRMLModelNode);
  void PrintSelf(ostream& os, vtkIndent indent) override;

  //--------------------------------------------------------------------------
  /// MRMLNode methods
  //--------------------------------------------------------------------------

  virtual vtkMRMLNode* CreateNodeInstance() override;

  /// The superclass copies all the content
  vtkMRMLCopyContentDefaultMacro(vtkMRMLParticlesNode);

  ///
  /// Get node XML tag name (like Volume, Model)
  virtual const char* GetNodeTagName() override {return "Particles";};

  ///
  /// get associated line display node or NULL if not set
  vtkMRMLParticlesDisplayNode* GetParticlesDisplayNode();

  /// Create a vtkMRMLParticlesDisplayNode colored by the first scalar array
  virtual void CreateDefaultDisplayNodes() override;

  /// Get all point scalar arrays in particles vtkPolyData
  void GetAvailableScalarNames(std::vector<std::string> &names);

  /// Get all point vector arrays in particles vtkPolyData
  void getAvailableVectorNames(std::vector<std::string> &names);

protected:
  vtkMRMLParticlesNode();
  ~vtkMRMLParticlesNode();
  vtkMRMLParticlesNode(const vtkMRMLParticlesNode&);
  void operator=(const vtkMRMLParticlesNode&);
};

#endif
