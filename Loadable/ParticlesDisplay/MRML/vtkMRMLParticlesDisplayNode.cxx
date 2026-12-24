/*=auto=========================================================================

Portions (c) Copyright 2005 Brigham and Women\"s Hospital (BWH) All Rights Reserved.

See COPYRIGHT.txt
or http://www.slicer.org/copyright/copyright.txt for details.

Program:   3D Slicer
Module:    $RCSfile: vtkMRMLVolumeDisplayNode.cxx,v $
Date:      $Date: 2006/03/17 15:10:10 $
Version:   $Revision: 1.2 $

=========================================================================auto=*/
#include "vtkMRMLParticlesDisplayNode.h"

// MRML includes
#include <vtkMRMLScene.h>
#include <vtkMRMLStorageNode.h>

// CIP includes
#include <vtkGlyph3DWithScaling.h>

// VTK includes
#include <vtkAlgorithmOutput.h>
#include <vtkAssignAttribute.h>
#include <vtkCylinderSource.h>
#include <vtkDataSetAttributes.h>
#include <vtkNew.h>
#include <vtkObjectFactory.h>
#include <vtkSphereSource.h>
#include <vtkTransform.h>
#include <vtkTransformFilter.h>
#include <vtkTransformPolyDataFilter.h>

//----------------------------------------------------------------------------
vtkMRMLNodeNewMacro(vtkMRMLParticlesDisplayNode);

//----------------------------------------------------------------------------
vtkMRMLParticlesDisplayNode::vtkMRMLParticlesDisplayNode()
{
  this->ParticlesType = vtkMRMLParticlesDisplayNode::ParticlesTypeAirway;
  this->GlyphType = vtkMRMLParticlesDisplayNode::GlyphTypeCylinder;
  this->ScaleFactor = 1.0;
  this->ParticleSize = 0.4;
  this->VectorsCoordinateSystem = vtkMRMLStorageNode::CoordinateSystemRAS;

  this->SphereSource = vtkSmartPointer<vtkSphereSource>::New();
  this->SphereSource->SetCenter( 0, 0, 0 );

  this->CylinderSource = vtkSmartPointer<vtkCylinderSource>::New();
  this->CylinderSource->SetRadius( 1.0 );
  this->CylinderSource->SetCenter( 0, 0, 0 );
  this->CylinderSource->SetResolution( 20 );
  this->CylinderSource->CappingOn();

  // The glyph filter aligns the X axis of the source with the vector. The axis of vtkCylinderSource is Y.
  vtkNew<vtkTransform> cylinderRotator;
  cylinderRotator->RotateZ( 90 );
  this->TransformPolyData = vtkSmartPointer<vtkTransformPolyDataFilter>::New();
  this->TransformPolyData->SetInputConnection( this->CylinderSource->GetOutputPort() );
  this->TransformPolyData->SetTransform( cylinderRotator.GetPointer() );

  this->AssignVector = vtkSmartPointer<vtkAssignAttribute>::New();

  this->Glypher = vtkSmartPointer<vtkGlyph3DWithScaling>::New();
  this->Glypher->SetInputConnection( this->AssignVector->GetOutputPort() );
  this->Glypher->ScalingXOff();
  this->Glypher->ScalingYOn();
  this->Glypher->ScalingZOn();
  this->Glypher->SetColorModeToColorByScalar();
  this->Glypher->SetScaleModeToScaleByScalar();
  this->Glypher->SetVectorModeToUseVector();
  this->Glypher->SetOrient( 1 );

  // When the vectors are in LPS, the glyphs are made in LPS and converted to RAS
  vtkNew<vtkTransform> transformRasLps;
  transformRasLps->Scale( -1, -1, 1 );
  this->ParticlesToVectorsSystem = vtkSmartPointer<vtkTransformFilter>::New();
  this->ParticlesToVectorsSystem->SetTransform( transformRasLps.GetPointer() );
  this->GlyphsToRAS = vtkSmartPointer<vtkTransformPolyDataFilter>::New();
  this->GlyphsToRAS->SetInputConnection( this->Glypher->GetOutputPort() );
  this->GlyphsToRAS->SetTransform( transformRasLps.GetPointer() );

  this->ScalarVisibility = 1;

  this->UpdatePolyDataPipeline();
}

//----------------------------------------------------------------------------
vtkMRMLParticlesDisplayNode::~vtkMRMLParticlesDisplayNode()
{
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::PrintSelf(ostream& os, vtkIndent indent)
{
  Superclass::PrintSelf(os,indent);

  vtkMRMLPrintBeginMacro(os, indent);
  vtkMRMLPrintIntMacro(ParticlesType);
  vtkMRMLPrintIntMacro(GlyphType);
  vtkMRMLPrintFloatMacro(ScaleFactor);
  vtkMRMLPrintFloatMacro(ParticleSize);
  vtkMRMLPrintStringMacro(ParticlesColorBy);
  vtkMRMLPrintEnumMacro(VectorsCoordinateSystem);
  vtkMRMLPrintEndMacro();
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::ReadXMLAttributes(const char** atts)
{
  MRMLNodeModifyBlocker blocker(this);

  Superclass::ReadXMLAttributes(atts);

  vtkMRMLReadXMLBeginMacro(atts);
  vtkMRMLReadXMLIntMacro(particlesType, ParticlesType);
  vtkMRMLReadXMLIntMacro(glyphType, GlyphType);
  vtkMRMLReadXMLFloatMacro(scaleFactor, ScaleFactor);
  vtkMRMLReadXMLFloatMacro(particleSize, ParticleSize);
  vtkMRMLReadXMLStringMacro(particlesColorBy, ParticlesColorBy);
  vtkMRMLReadXMLEnumMacro(vectorsCoordinateSystem, VectorsCoordinateSystem);
  vtkMRMLReadXMLEndMacro();
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::WriteXML(ostream& of, int nIndent)
{
  Superclass::WriteXML(of, nIndent);

  vtkMRMLWriteXMLBeginMacro(of);
  vtkMRMLWriteXMLIntMacro(particlesType, ParticlesType);
  vtkMRMLWriteXMLIntMacro(glyphType, GlyphType);
  vtkMRMLWriteXMLFloatMacro(scaleFactor, ScaleFactor);
  vtkMRMLWriteXMLFloatMacro(particleSize, ParticleSize);
  vtkMRMLWriteXMLStringMacro(particlesColorBy, ParticlesColorBy);
  vtkMRMLWriteXMLEnumMacro(vectorsCoordinateSystem, VectorsCoordinateSystem);
  vtkMRMLWriteXMLEndMacro();
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::CopyContent(vtkMRMLNode* anode, bool deepCopy/*=true*/)
{
  MRMLNodeModifyBlocker blocker(this);
  Superclass::CopyContent(anode, deepCopy);

  // The superclass copies the active scalar, which is ParticlesColorBy
  vtkMRMLCopyBeginMacro(anode);
  vtkMRMLCopyIntMacro(ParticlesType);
  vtkMRMLCopyIntMacro(GlyphType);
  vtkMRMLCopyFloatMacro(ScaleFactor);
  vtkMRMLCopyFloatMacro(ParticleSize);
  vtkMRMLCopyEnumMacro(VectorsCoordinateSystem);
  vtkMRMLCopyEndMacro();
}

//----------------------------------------------------------------------------
vtkAlgorithmOutput* vtkMRMLParticlesDisplayNode::GetOutputMeshConnection()
{
  // Mesh with the active scalar, and without the particles removed by the threshold when it is enabled
  vtkAlgorithmOutput* particles = Superclass::GetOutputMeshConnection();
  if (!this->GetInputMeshConnection())
    {
    return particles;
    }
  if (this->VectorsCoordinateSystem == vtkMRMLStorageNode::CoordinateSystemLPS)
    {
    this->ParticlesToVectorsSystem->SetInputConnection(particles);
    this->AssignVector->SetInputConnection(this->ParticlesToVectorsSystem->GetOutputPort());
    return this->GlyphsToRAS->GetOutputPort();
    }
  this->AssignVector->SetInputConnection(particles);
  return this->Glypher->GetOutputPort();
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::SetParticlesType(int type)
{
  if (this->ParticlesType == type)
    {
    return;
    }
  this->ParticlesType = type;
  this->UpdatePolyDataPipeline();
  this->Modified();
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::SetGlyphType(int type)
{
  if (this->GlyphType == type)
    {
    return;
    }
  this->GlyphType = type;
  this->UpdatePolyDataPipeline();
  this->Modified();
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::SetScaleFactor(double factor)
{
  if (this->ScaleFactor == factor)
    {
    return;
    }
  this->ScaleFactor = factor;
  this->UpdatePolyDataPipeline();
  this->Modified();
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::SetParticleSize(double size)
{
  if (this->ParticleSize == size)
    {
    return;
    }
  this->ParticleSize = size;
  this->UpdatePolyDataPipeline();
  this->Modified();
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::SetVectorsCoordinateSystem(int system)
{
  if (this->VectorsCoordinateSystem == system)
    {
    return;
    }
  this->VectorsCoordinateSystem = system;
  this->Modified();
}

//----------------------------------------------------------------------------
const char* vtkMRMLParticlesDisplayNode::GetVectorsCoordinateSystemAsString(int system)
{
  return vtkMRMLStorageNode::GetCoordinateSystemTypeAsString(system);
}

//----------------------------------------------------------------------------
int vtkMRMLParticlesDisplayNode::GetVectorsCoordinateSystemFromString(const char* name)
{
  return vtkMRMLStorageNode::GetCoordinateSystemTypeFromString(name);
}

//----------------------------------------------------------------------------
const char* vtkMRMLParticlesDisplayNode::GetParticlesColorBy()
{
  return this->GetActiveScalarName();
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::SetParticlesColorBy(const char* name)
{
  // It calls UpdateAssignedAttribute(), which updates the pipeline of the superclass and the scalar range
  this->SetActiveScalar(name, vtkAssignAttribute::POINT_DATA);
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesDisplayNode::UpdatePolyDataPipeline()
{
  this->SphereSource->SetRadius( this->ParticleSize );
  this->CylinderSource->SetHeight( this->ParticleSize );
  this->Glypher->SetScaleFactor( this->ScaleFactor );

  if (this->GlyphType == vtkMRMLParticlesDisplayNode::GlyphTypeSphere)
    {
    this->Glypher->SetSourceConnection( this->SphereSource->GetOutputPort() );
    }
  else
    {
    this->Glypher->SetSourceConnection( this->TransformPolyData->GetOutputPort() );
    }

  const char* vectorName = "hevec2";
  if (this->ParticlesType == vtkMRMLParticlesDisplayNode::ParticlesTypeVessel)
    {
    vectorName = "hevec0";
    }
  else if (this->ParticlesType == vtkMRMLParticlesDisplayNode::ParticlesTypeFissure)
    {
    vectorName = "hevec1";
    }
  this->AssignVector->Assign(vectorName, vtkDataSetAttributes::VECTORS, vtkAssignAttribute::POINT_DATA);
}
