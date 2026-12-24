/*=auto=========================================================================

Portions (c) Copyright 2005 Brigham and Women's Hospital (BWH) All Rights Reserved.

See COPYRIGHT.txt
or http://www.slicer.org/copyright/copyright.txt for details.

Program:   3D Slicer
Module:    $RCSfile: vtkMRMLAirwayNode.cxx,v $
Date:      $Date: 2006/03/03 22:26:39 $
Version:   $Revision: 1.3 $

=========================================================================auto=*/
// RegionType includes
#include "vtkMRMLRegionTypeDisplayNode.h"
#include "vtkMRMLRegionTypeNode.h"

// MRML includes
#include <vtkMRMLColorTableNode.h>
#include <vtkMRMLScene.h>

// CIP includes
#include <cipChestConventions.h>

// VTK includes
#include <vtkAlgorithm.h>
#include <vtkAlgorithmOutput.h>
#include <vtkDataArray.h>
#include <vtkImageData.h>
#include <vtkLookupTable.h>
#include <vtkNew.h>
#include <vtkObjectFactory.h>
#include <vtkPointData.h>

namespace
{
//-----------------------------------------------------------------------------
/// Find the regions and the types of the values. The values that do not fit in two bytes are ignored.
template <class T>
void FindRegionsAndTypes(const T* values, vtkIdType numberOfValues, bool* regions, bool* types)
{
  for (vtkIdType i = 0; i < numberOfValues; i++)
    {
    const double value = static_cast<double>(values[i]);
    if (value > 0 && value <= VTK_UNSIGNED_SHORT_MAX)
      {
      const unsigned short label = static_cast<unsigned short>(value);
      regions[label & 0xff] = true;
      types[label >> 8] = true;
      }
    }
}
}

//------------------------------------------------------------------------------
vtkMRMLNodeNewMacro(vtkMRMLRegionTypeNode);

//-----------------------------------------------------------------------------
vtkMRMLRegionTypeNode::vtkMRMLRegionTypeNode()
{
  // Do not set the obsolete attribute "LabelMap": the nodes with it are loaded as vtkMRMLLabelMapVolumeNode
}

//-----------------------------------------------------------------------------
vtkMRMLRegionTypeNode::~vtkMRMLRegionTypeNode()
{
}

//----------------------------------------------------------------------------
void vtkMRMLRegionTypeNode::PrintSelf(ostream& os, vtkIndent indent)
{
  Superclass::PrintSelf(os,indent);
}

//---------------------------------------------------------------------------
void vtkMRMLRegionTypeNode::ProcessMRMLEvents ( vtkObject *caller,
                                           unsigned long event,
                                           void *callData )
{
  Superclass::ProcessMRMLEvents(caller, event, callData);

  // did the image data change?
  if (this->ImageDataConnection != 0 &&
      this->ImageDataConnection->GetProducer() == vtkAlgorithm::SafeDownCast(caller) &&
      event == vtkCommand::ModifiedEvent)
    {
    this->UpdateAvailableRegionsAndTypes();
    vtkMRMLRegionTypeDisplayNode *dnode = this->GetRegionTypeDisplayNode();
    if (dnode)
      {
      dnode->InitializeLookupTable(this, 0.0);
      }
    }
}

//----------------------------------------------------------------------------
void vtkMRMLRegionTypeNode::SetAndObserveImageData(vtkImageData *ImageData)
{
  Superclass::SetAndObserveImageData(ImageData);

  // Always: a range check does not detect that some of the regions or types are not in the new image
  this->UpdateAvailableRegionsAndTypes();
  vtkMRMLRegionTypeDisplayNode *dnode = this->GetRegionTypeDisplayNode();
  // The scenes have the colors
  if (ImageData && dnode && !(this->GetScene() && this->GetScene()->IsImporting()))
    {
    dnode->ShowAllRegionTypes(this, 0.0);
    }
}

//----------------------------------------------------------------------------
void vtkMRMLRegionTypeNode::CreateDefaultDisplayNodes()
{
  if (this->GetRegionTypeDisplayNode())
    {
    return;
    }
  vtkMRMLScene* scene = this->GetScene();
  if (!scene)
    {
    vtkErrorMacro("CreateDefaultDisplayNodes failed: the node is not in a scene");
    return;
    }

  // The table belongs to this node because the display node changes the colors and the visibility of the labels
  vtkNew<vtkMRMLColorTableNode> colorNode;
  colorNode->SetTypeToUser();
  colorNode->SetName(scene->GenerateUniqueName("ChestRTColorTable").c_str());
  colorNode->SetDescription("Colors of the chest regions and types of a labelmap");
  colorNode->SetNumberOfColors(256);
  colorNode->GetLookupTable()->SetTableRange(0, 255);
  scene->AddNode(colorNode.GetPointer());

  vtkMRMLRegionTypeDisplayNode* displayNode = vtkMRMLRegionTypeDisplayNode::SafeDownCast(
    scene->AddNewNodeByClass("vtkMRMLRegionTypeDisplayNode"));
  if (!displayNode)
    {
    vtkErrorMacro("CreateDefaultDisplayNodes failed: vtkMRMLRegionTypeDisplayNode is not registered");
    return;
    }
  displayNode->SetAndObserveColorNodeID(colorNode->GetID());
  this->SetAndObserveDisplayNodeID(displayNode->GetID());

  this->UpdateAvailableRegionsAndTypes();
  displayNode->ShowAllRegionTypes(this, 0.0);
}

//----------------------------------------------------------------------------
void vtkMRMLRegionTypeNode::GetAvailableRegionsRange(unsigned char &min, unsigned char &max)
{
  min = 0;
  max = 0;
  for (unsigned int i=0; i<this->AvailableRegions.size(); i++)
    {
    min = this->AvailableRegions[i] < min ? this->AvailableRegions[i] : min;
    max = this->AvailableRegions[i] > max ? this->AvailableRegions[i] : max;
    }
}

//----------------------------------------------------------------------------
void vtkMRMLRegionTypeNode::GetAvailableTypesRange(unsigned char &min, unsigned char &max)
{
  min = 0;
  max = 0;
  for (unsigned int i=0; i<this->AvailableTypes.size(); i++)
    {
    min = this->AvailableTypes[i] < min ? this->AvailableTypes[i] : min;
    max = this->AvailableTypes[i] > max ? this->AvailableTypes[i] : max;
    }
}

//----------------------------------------------------------------------------
void vtkMRMLRegionTypeNode::UpdateAvailableRegionsAndTypes()
{
  AvailableRegionNames.clear();
  AvailableTypeNames.clear();
  AvailableRegions.clear();
  AvailableTypes.clear();

  vtkImageData* image = this->GetImageData();
  if (image == 0)
  {
    return;
  }

  if (image->GetNumberOfScalarComponents() != 1)
    {
    vtkErrorMacro("Only one component data is supported by this module");
    return;
    }
  if (image->GetScalarType() == VTK_FLOAT || image->GetScalarType() == VTK_DOUBLE)
    {
    vtkErrorMacro("Only integer data is supported by this module");
    return;
    }

  vtkDataArray* a = image->GetPointData()->GetScalars();
  if (!a)
    {
    return;
    }

  // The undefined region and type (0) are always available
  bool regions[256] = {true};
  bool types[256] = {true};
  switch (a->GetDataType())
    {
    vtkTemplateMacro(FindRegionsAndTypes(static_cast<const VTK_TT*>(a->GetVoidPointer(0)), a->GetNumberOfTuples(),
                                         regions, types));
    }

  // CIP does not check the range of the values
  cip::ChestConventions cc;
  for (int i=0; i< 256; i++)
    {
    if (regions[i])
      {
      AvailableRegions.push_back( i );
      AvailableRegionNames.push_back( i < cc.GetNumberOfEnumeratedChestRegions() ?
                                      cc.GetChestRegionName( i ) : "Region " + std::to_string( i ) );
      }
    if (types[i])
      {
      AvailableTypes.push_back( i );
      AvailableTypeNames.push_back( i < cc.GetNumberOfEnumeratedChestTypes() ?
                                    cc.GetChestTypeName( i ) : "Type " + std::to_string( i ) );
      }
    }
}

//----------------------------------------------------------------------------
vtkMRMLRegionTypeDisplayNode* vtkMRMLRegionTypeNode::GetRegionTypeDisplayNode()
{
  return vtkMRMLRegionTypeDisplayNode::SafeDownCast(this->GetDisplayNode());
}

