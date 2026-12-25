/*=auto=========================================================================

  Portions (c) Copyright 2005 Brigham and Women's Hospital (BWH) All Rights Reserved.

  See COPYRIGHT.txt
  or http://www.slicer.org/copyright/copyright.txt for details.

  Program:   3D Slicer
  Module:    $RCSfile: vtkMRMLLabelMapVolumeDisplayNode.h,v $
  Date:      $Date: 2006/03/19 17:12:29 $
  Version:   $Revision: 1.3 $

=========================================================================auto=*/

#ifndef __vtkMRMLRegionTypeDisplayNode_h
#define __vtkMRMLRegionTypeDisplayNode_h

#include "vtkMRMLLabelMapVolumeDisplayNode.h"
#include "vtkSlicerRegionTypeModuleMRMLExport.h"

class vtkMRMLColorTableNode;
class vtkMRMLRegionTypeNode;

/// \brief MRML node that displays a labelmap whose values encode a chest region and a chest type.
///
/// The colors and the visibility of the labels are stored in the color node. It must be a table that can be edited
/// (see vtkMRMLRegionTypeNode::CreateDefaultDisplayNodes()): the tables of Slicer are never modified.
/// regionTypeColorBlend is the weight of the color of the type: 0 use region color, 1 use type color.
class VTK_SLICER_REGIONTYPE_MODULE_MRML_EXPORT vtkMRMLRegionTypeDisplayNode   : public vtkMRMLLabelMapVolumeDisplayNode
{
  public:
  static vtkMRMLRegionTypeDisplayNode *New();
  vtkTypeMacro(vtkMRMLRegionTypeDisplayNode,vtkMRMLLabelMapVolumeDisplayNode);
  void PrintSelf(ostream& os, vtkIndent indent) override;

  virtual vtkMRMLNode* CreateNodeInstance() override;

  /// The superclass copies all the content
  vtkMRMLCopyContentDefaultMacro(vtkMRMLRegionTypeDisplayNode);

  ///
  /// Get node XML tag name (like Volume, Model)
  virtual const char* GetNodeTagName() override {return "RegionTypeDisplayNode";};

  ///
  /// Sets visibility for specific region/type combination.
  virtual void SetRegionTypeVisibility(unsigned char region, unsigned char type,
                                      int visibility, double regionTypeColorBlend);
  ///
  /// Hides all regions/types.
  virtual void HideAllRegionTypes(vtkMRMLRegionTypeNode* node);

  ///
  /// Sets all regions/types visible.
  virtual void ShowAllRegionTypes(vtkMRMLRegionTypeNode* node, double regionTypeColorBlend);

  ///
  /// Sets all types visible for a specified region
  virtual void ShowAllRegions(vtkMRMLRegionTypeNode* node,
                              unsigned char type, double regionTypeColorBlend);

  ///
  /// Sets all regions visible for a specified type
  virtual void ShowAllTypes(vtkMRMLRegionTypeNode* node,
                            unsigned char region, double regionTypeColorBlend);

  ///
  /// Sets specified region/type visible
  virtual void ShowSelectedRegionType(vtkMRMLRegionTypeNode* node,
                                      unsigned char region, unsigned char type,
                                      double regionTypeColorBlend);

  ///
  /// Region, type and color blend of the last call to one of the previous Show methods. They are saved in the scene.
  /// The region or the type is -1 if all of them are shown. The blend is 0 if it was not set.
  int GetShownRegion();
  int GetShownType();
  double GetShownColorBlend();

  ///
  /// Make the color table large enough for all the region/type values in ImageData, and name the colors.
  /// The colors and the visibility of the existing values are not changed.
  virtual void InitializeLookupTable(vtkMRMLRegionTypeNode* node, double regionTypeColorBlend);

protected:

  vtkMRMLRegionTypeDisplayNode();
  virtual ~vtkMRMLRegionTypeDisplayNode();
  vtkMRMLRegionTypeDisplayNode(const vtkMRMLRegionTypeDisplayNode&);
  void operator=(const vtkMRMLRegionTypeDisplayNode&);

  ///
  /// returns LUT index for a given region and type
  int GetLUTIndex(unsigned char region, unsigned char type)
  {
    return  type*256 + region;
  };

  ///
  /// returns the color node if its colors can be edited, NULL otherwise
  vtkMRMLColorTableNode* GetEditableColorTableNode();

  ///
  /// shows the combinations of the available regions and types. Use -1 to select all the regions or all the types
  void ShowRegionTypes(vtkMRMLRegionTypeNode* node, int region, int type, double regionTypeColorBlend);
};

#endif
