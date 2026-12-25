/*=auto=========================================================================

Portions (c) Copyright 2005 Brigham and Women\"s Hospital (BWH) All Rights Reserved.

See COPYRIGHT.txt
or http://www.slicer.org/copyright/copyright.txt for details.

Program:   3D Slicer
Module:    $RCSfile: vtkMRMLVolumeDisplayNode.cxx,v $
Date:      $Date: 2006/03/17 15:10:10 $
Version:   $Revision: 1.2 $

=========================================================================auto=*/
#include "vtkMRMLRegionTypeDisplayNode.h"

// RegionType includes
#include "vtkMRMLRegionTypeNode.h"

// MRML includes
#include <vtkMRMLColorTableNode.h>
#include <vtkMRMLScene.h>

// CIP includes
#include <cipChestConventions.h>

// VTK includes
#include <vtkLookupTable.h>
#include <vtkObjectFactory.h>

// STD includes
#include <sstream>
#include <string>
#include <vector>

namespace
{
const char* const ShownRegionAttribute = "RegionType.ShownRegion";
const char* const ShownTypeAttribute = "RegionType.ShownType";
const char* const ShownColorBlendAttribute = "RegionType.ShownColorBlend";

//----------------------------------------------------------------------------
template <class T> void SetValue(vtkMRMLNode* node, const char* attribute, T value)
{
  std::ostringstream text;
  text << value;
  node->SetAttribute(attribute, text.str().c_str());
}

//----------------------------------------------------------------------------
template <class T> T GetValue(vtkMRMLNode* node, const char* attribute, T defaultValue)
{
  const char* text = node->GetAttribute(attribute);
  T value;
  return (text && std::istringstream(text) >> value) ? value : defaultValue;
}
}

//----------------------------------------------------------------------------
vtkMRMLNodeNewMacro(vtkMRMLRegionTypeDisplayNode);

//----------------------------------------------------------------------------
vtkMRMLRegionTypeDisplayNode::vtkMRMLRegionTypeDisplayNode()
{
}

//----------------------------------------------------------------------------
vtkMRMLRegionTypeDisplayNode::~vtkMRMLRegionTypeDisplayNode()
{
}

//----------------------------------------------------------------------------
void vtkMRMLRegionTypeDisplayNode::PrintSelf(ostream& os, vtkIndent indent)
{
  Superclass::PrintSelf(os,indent);
}

//-------------------------------------------
vtkMRMLColorTableNode* vtkMRMLRegionTypeDisplayNode::GetEditableColorTableNode()
{
  vtkMRMLColorTableNode* colorNode = vtkMRMLColorTableNode::SafeDownCast( this->GetColorNode() );
  if (colorNode && colorNode->GetLookupTable() &&
      (colorNode->GetType() == vtkMRMLColorTableNode::User || colorNode->GetType() == vtkMRMLColorTableNode::File))
  {
    return colorNode;
  }
  return NULL;
}

//-------------------------------------------
void vtkMRMLRegionTypeDisplayNode::SetRegionTypeVisibility(unsigned char region, unsigned char type,
                                                             int visibility, double regionTypeColorBlend)
{
  vtkMRMLColorTableNode* colorNode = this->GetEditableColorTableNode();
  int index = this->GetLUTIndex(region, type);
  if (colorNode == 0 || index >= colorNode->GetNumberOfColors())
  {
    return;
  }

  // Gray for the values that are not in the conventions
  double typeColor[3] = {0.5, 0.5, 0.5};
  double regionColor[3] = {0.5, 0.5, 0.5};
  cip::ChestConventions cc;
  if (type < cc.GetNumberOfEnumeratedChestTypes())
  {
    cc.GetChestTypeColor(type, typeColor);
  }
  if (region < cc.GetNumberOfEnumeratedChestRegions())
  {
    cc.GetChestRegionColor(region, regionColor);
  }
  double color[3];
  for (int i=0; i<3; i++)
  {
    color[i] = (1.0 - regionTypeColorBlend) * regionColor[i] +
                      regionTypeColorBlend * typeColor[i];
  }
  // The background (no region and no type) is always transparent
  colorNode->SetColor(index, color[0], color[1], color[2], visibility && index > 0 ? 1.0 : 0.0);
}

//-------------------------------------------
void vtkMRMLRegionTypeDisplayNode::ShowRegionTypes(vtkMRMLRegionTypeNode* node, int region, int type,
                                                   double regionTypeColorBlend)
{
  if (!node)
  {
    return;
  }
  this->InitializeLookupTable(node, regionTypeColorBlend);
  vtkMRMLColorTableNode* colorNode = this->GetEditableColorTableNode();
  if (!colorNode)
  {
    return;
  }
  SetValue(this, ShownRegionAttribute, region);
  SetValue(this, ShownTypeAttribute, type);
  SetValue(this, ShownColorBlendAttribute, regionTypeColorBlend);

  // Notify all the changes of the table at once
  MRMLNodeModifyBlocker blocker(colorNode);
  const std::vector<unsigned char>& regions = node->GetAvailableRegions();
  const std::vector<unsigned char>& types = node->GetAvailableTypes();
  for (size_t t=0; t<types.size(); t++)
  {
    for (size_t r=0; r<regions.size(); r++)
    {
      const bool visible = (region < 0 || region == regions[r]) && (type < 0 || type == types[t]);
      this->SetRegionTypeVisibility(regions[r], types[t], visible, regionTypeColorBlend);
    }
  }
}

//-------------------------------------------
int vtkMRMLRegionTypeDisplayNode::GetShownRegion()
{
  return GetValue(this, ShownRegionAttribute, -1);
}

//-------------------------------------------
int vtkMRMLRegionTypeDisplayNode::GetShownType()
{
  return GetValue(this, ShownTypeAttribute, -1);
}

//-------------------------------------------
double vtkMRMLRegionTypeDisplayNode::GetShownColorBlend()
{
  return GetValue(this, ShownColorBlendAttribute, 0.0);
}

//-------------------------------------------
void vtkMRMLRegionTypeDisplayNode::HideAllRegionTypes(vtkMRMLRegionTypeNode* node)
{
  if (!node)
  {
    return;
  }
  vtkMRMLColorTableNode* colorNode = this->GetEditableColorTableNode();
  if (!colorNode)
  {
    return;
  }
  MRMLNodeModifyBlocker blocker(colorNode);
  const std::vector<unsigned char>& regions = node->GetAvailableRegions();
  const std::vector<unsigned char>& types = node->GetAvailableTypes();
  for (size_t t=0; t<types.size(); t++)
  {
    for (size_t r=0; r<regions.size(); r++)
    {
      this->SetRegionTypeVisibility(regions[r], types[t], 0, 0);
    }
  }
}

//-------------------------------------------
void vtkMRMLRegionTypeDisplayNode::ShowAllRegionTypes(vtkMRMLRegionTypeNode* node, double regionTypeColorBlend)
{
  this->ShowRegionTypes(node, -1, -1, regionTypeColorBlend);
}

//-------------------------------------------
void vtkMRMLRegionTypeDisplayNode::ShowSelectedRegionType(vtkMRMLRegionTypeNode* node,
                                                            unsigned char region, unsigned char type,
                                                            double regionTypeColorBlend)
{
  this->ShowRegionTypes(node, region, type, regionTypeColorBlend);
}

//-------------------------------------------
void vtkMRMLRegionTypeDisplayNode::ShowAllRegions(vtkMRMLRegionTypeNode* node,
                                                    unsigned char type,
                                                    double regionTypeColorBlend)
{
  this->ShowRegionTypes(node, -1, type, regionTypeColorBlend);
}

//-------------------------------------------
void vtkMRMLRegionTypeDisplayNode::ShowAllTypes(vtkMRMLRegionTypeNode* node,
                                                  unsigned char region,
                                                  double regionTypeColorBlend)
{
  this->ShowRegionTypes(node, region, -1, regionTypeColorBlend);
}

//-------------------------------------------
void vtkMRMLRegionTypeDisplayNode::InitializeLookupTable(
  vtkMRMLRegionTypeNode* node, double vtkNotUsed(regionTypeColorBlend))
{
  vtkMRMLColorTableNode* colorNode = this->GetEditableColorTableNode();
  if (colorNode == 0 || node == 0)
  {
    return;
  }

  const std::vector<unsigned char>& regions = node->GetAvailableRegions();
  const std::vector<unsigned char>& types = node->GetAvailableTypes();
  if (regions.empty() || types.empty())
  {
    return;
  }

  MRMLNodeModifyBlocker blocker(colorNode);
  // The values are in increasing order. The index of the last color is the largest value.
  const int size = this->GetLUTIndex(regions.back(), types.back()) + 1;
  if (colorNode->GetNumberOfColors() < size)
  {
    colorNode->SetNumberOfColors(size);
  }
  colorNode->GetLookupTable()->SetTableRange(0, colorNode->GetNumberOfColors() - 1);

  const std::vector<std::string>& regionNames = node->GetAvailableRegionNames();
  const std::vector<std::string>& typeNames = node->GetAvailableTypeNames();
  for (size_t t=0; t<types.size(); t++)
  {
    for (size_t r=0; r<regions.size(); r++)
    {
      const std::string name = regionNames[r] + " - " + typeNames[t];
      colorNode->SetColorName(this->GetLUTIndex(regions[r], types[t]), name.c_str());
    }
  }
}
