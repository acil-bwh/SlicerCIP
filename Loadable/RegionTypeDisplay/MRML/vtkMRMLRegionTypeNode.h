/*=auto=========================================================================

  Portions (c) Copyright 2005 Brigham and Women's Hospital (BWH) All Rights Reserved.

  See COPYRIGHT.txt
  or http://www.slicer.org/copyright/copyright.txt for details.

  Program:   3D Slicer
  Module:    $RCSfile: vtkMRMLAirwayNode.h,v $
  Date:      $Date: 2006/03/19 17:12:28 $
  Version:   $Revision: 1.6 $

=========================================================================auto=*/
/// vtkMRMLRegionTypeNode - MRML node to represent a labelmap whose values encode a chest region and a chest type.
///
/// The region is in the lower byte of the value and the type is in the upper byte (see cip::ChestConventions).
/// Visualization parameters for these nodes are controlled by the vtkMRMLRegionTypeDisplayNode class.
//

#ifndef __vtkMRMLRegionTypeNode_h
#define __vtkMRMLRegionTypeNode_h

#include "vtkMRMLLabelMapVolumeNode.h"
#include "vtkSlicerRegionTypeModuleMRMLExport.h"

// STD includes
#include <vector>
#include <string>

class vtkMRMLRegionTypeDisplayNode;

class VTK_SLICER_REGIONTYPE_MODULE_MRML_EXPORT vtkMRMLRegionTypeNode : public vtkMRMLLabelMapVolumeNode
{
public:
  static vtkMRMLRegionTypeNode *New();
  vtkTypeMacro(vtkMRMLRegionTypeNode,vtkMRMLLabelMapVolumeNode);
  void PrintSelf(ostream& os, vtkIndent indent) override;

  //--------------------------------------------------------------------------
  /// MRMLNode methods
  //--------------------------------------------------------------------------

  virtual vtkMRMLNode* CreateNodeInstance() override;

  /// The superclass copies all the content
  vtkMRMLCopyContentDefaultMacro(vtkMRMLRegionTypeNode);

  ///
  /// Get node XML tag name (like Volume, Model)
  virtual const char* GetNodeTagName() override {return "RegionType";};

  ///
  /// Returns RegionType Display node
  vtkMRMLRegionTypeDisplayNode* GetRegionTypeDisplayNode();

  ///
  /// Create a vtkMRMLRegionTypeDisplayNode with its own color table, where all the regions and types are visible
  virtual void CreateDefaultDisplayNodes() override;

  ///
  /// In addition to Superclass SetAndObserveImageData also
  /// call UpdateAvailableRegionsAndTypes
  virtual void SetAndObserveImageData(vtkImageData *ImageData) override;

  ///
  /// Call UpdateAvailableRegionsAndTypes when image data changes
  virtual void ProcessMRMLEvents ( vtkObject * /*caller*/,
                                   unsigned long /*event*/,
                                   void * /*callData*/ ) override;

  ///
  /// Returns vector of all regions encoded in ImageData
  std::vector<unsigned char> &  GetAvailableRegions()
  {
    return AvailableRegions;
  }

  ///
  /// Returns vector of all types encoded in ImageData
  std::vector<unsigned char> &  GetAvailableTypes()
  {
    return AvailableTypes;
  }

  ///
  /// Returns vector of all region names encoded in ImageData
  std::vector<std::string>&  GetAvailableRegionNames()
  {
    return AvailableRegionNames;
  }

  ///
  /// Returns vector of all type names encoded in ImageData
  std::vector<std::string>&  GetAvailableTypeNames()
  {
    return AvailableTypeNames;
  }

  ///
  /// Returns region given a voxel image value
  unsigned char GetChestRegionFromValue(unsigned short value)
  {
    return value - ((value >> 8) << 8);
  }

  ///
  /// Returns type given a voxel image value
  unsigned char GetChestTypeFromValue(unsigned short value)
  {
    return (value >> 8);
  }

  ///
  /// Returns range of region values encoded in ImageData
  void GetAvailableRegionsRange(unsigned char &min, unsigned char &max);

  ///
  /// Returns range of type values encoded in ImageData
  void GetAvailableTypesRange(unsigned char &min, unsigned char &max);

  ///
  /// Updates all internal caches of regions and types
  void UpdateAvailableRegionsAndTypes();

protected:
  vtkMRMLRegionTypeNode();
  virtual ~vtkMRMLRegionTypeNode();
  vtkMRMLRegionTypeNode(const vtkMRMLRegionTypeNode&);
  void operator=(const vtkMRMLRegionTypeNode&);

  std::vector<unsigned char> AvailableRegions;
  std::vector<unsigned char> AvailableTypes;

  std::vector<std::string> AvailableRegionNames;
  std::vector<std::string> AvailableTypeNames;
};

#endif
