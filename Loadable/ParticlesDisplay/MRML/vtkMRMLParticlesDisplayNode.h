/*=auto=========================================================================

  Portions (c) Copyright 2005 Brigham and Women's Hospital (BWH) All Rights Reserved.

  See COPYRIGHT.txt
  or http://www.slicer.org/copyright/copyright.txt for details.

  Program:   3D Slicer
  Module:    $RCSfile: vtkMRMLLabelMapVolumeDisplayNode.h,v $
  Date:      $Date: 2006/03/19 17:12:29 $
  Version:   $Revision: 1.3 $

=========================================================================auto=*/

#ifndef __vtkMRMLParticlesDisplayNode_h
#define __vtkMRMLParticlesDisplayNode_h

#include "vtkMRMLModelDisplayNode.h"
#include "vtkSlicerParticlesDisplayModuleMRMLExport.h"

// VTK includes
#include <vtkSmartPointer.h>

class vtkAssignAttribute;
class vtkCylinderSource;
class vtkGlyph3DWithScaling;
class vtkSphereSource;
class vtkTransformFilter;
class vtkTransformPolyDataFilter;

/// \brief MRML node that displays the particles of a model as glyphs.
///
/// The output of the display pipeline is a glyph (cylinder or sphere) for each point of the mesh. The glyph is
/// oriented with the vector array that corresponds to the type of the particles, and it is scaled and colored with the
/// active scalar array.
class VTK_SLICER_PARTICLESDISPLAY_MODULE_MRML_EXPORT vtkMRMLParticlesDisplayNode   : public vtkMRMLModelDisplayNode
{
  public:
  static vtkMRMLParticlesDisplayNode *New();
  vtkTypeMacro(vtkMRMLParticlesDisplayNode,vtkMRMLModelDisplayNode);
  void PrintSelf(ostream& os, vtkIndent indent) override;

  virtual vtkMRMLNode* CreateNodeInstance() override;

  /// Copy the display properties, but not the ID, the name or the references
  vtkMRMLCopyContentMacro(vtkMRMLParticlesDisplayNode);

  ///
  /// Get node XML tag name (like Volume, Model)
  virtual const char* GetNodeTagName() override {return "ParticlesDisplayNode";};

  /// Read node attributes from XML file.
  /// \sa vtkMRMLParser
  virtual void ReadXMLAttributes( const char** atts) override;

  /// Write this node's information to a MRML file in XML format.
  /// \sa vtkMRMLScene::Commit()
  virtual void WriteXML(ostream& of, int indent) override;

  /// Return the glyphs, or the output of the superclass while there is no input mesh.
  virtual vtkAlgorithmOutput* GetOutputMeshConnection() override;

  /// Update the glyph pipeline based on this node attributes.
  /// The setters of this class call it: there is no need to call it from outside.
  virtual void UpdatePolyDataPipeline();

  enum
  {
    ParticlesTypeAirway = 0,
    ParticlesTypeVessel = 1,
    ParticlesTypeFissure = 2,
  };

  enum
  {
    GlyphTypeCylinder = 0,
    GlyphTypeSphere = 1,
  };

  /// Description:
  /// Particles Type to display from the enum above. The Particles Types are mutually exclusive.
  vtkGetMacro ( ParticlesType, int );
  /// It selects the array with the orientation of the glyphs: hevec2 (airway), hevec0 (vessel) or hevec1 (fissure).
  virtual void SetParticlesType(int type);

  /// Description:
  /// Glyph Type, 0 cylinder, 1 sphere
  vtkGetMacro ( GlyphType, int );
  virtual void SetGlyphType(int type);

  /// Description:
  /// Scale factor of the glyphs. The scalar array scales only the Y and Z axis (the radius of the cylinder).
  vtkGetMacro ( ScaleFactor, double );
  virtual void SetScaleFactor(double factor);

  /// Description:
  /// Particles size along the X axis (height of the cylinder, radius of the sphere), before the scale factor.
  vtkGetMacro ( ParticleSize, double );
  virtual void SetParticleSize(double size);

  /// Description:
  /// Name of the point array that colors and scales the glyphs. It is the active scalar of the display node, so that
  /// other modules (Models, color legend) see and can change the same array.
  virtual const char* GetParticlesColorBy();
  virtual void SetParticlesColorBy(const char* name);

  /// Description:
  /// Coordinate system of the vector arrays: vtkMRMLStorageNode::CoordinateSystemRAS (default) or CoordinateSystemLPS.
  /// Slicer converts to RAS the points of the files in LPS, such as the particles of CIP, but not these arrays.
  vtkGetMacro ( VectorsCoordinateSystem, int );
  virtual void SetVectorsCoordinateSystem(int system);
  static const char* GetVectorsCoordinateSystemAsString(int system);
  static int GetVectorsCoordinateSystemFromString(const char* name);

protected:

  vtkMRMLParticlesDisplayNode();
  virtual ~vtkMRMLParticlesDisplayNode();
  vtkMRMLParticlesDisplayNode(const vtkMRMLParticlesDisplayNode&);
  void operator=(const vtkMRMLParticlesDisplayNode&);

  int     ParticlesType;
  int     GlyphType;
  double  ScaleFactor;
  double  ParticleSize;
  int     VectorsCoordinateSystem;

  vtkSmartPointer<vtkGlyph3DWithScaling>        Glypher;
  vtkSmartPointer<vtkSphereSource>              SphereSource;
  vtkSmartPointer<vtkCylinderSource>            CylinderSource;
  vtkSmartPointer<vtkAssignAttribute>           AssignVector;
  vtkSmartPointer<vtkTransformPolyDataFilter>   TransformPolyData;
  vtkSmartPointer<vtkTransformFilter>           ParticlesToVectorsSystem;
  vtkSmartPointer<vtkTransformPolyDataFilter>   GlyphsToRAS;
};

#endif
