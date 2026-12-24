/*=auto=========================================================================

Portions (c) Copyright 2005 Brigham and Women's Hospital (BWH) All Rights Reserved.

See COPYRIGHT.txt
or http://www.slicer.org/copyright/copyright.txt for details.

Program:   3D Slicer
Module:    $RCSfile: vtkMRMLParticlesNode.cxx,v $
Date:      $Date: 2006/03/03 22:26:39 $
Version:   $Revision: 1.3 $

=========================================================================auto=*/

// ParticlesDisplay includes
#include "vtkMRMLParticlesDisplayNode.h"
#include "vtkMRMLParticlesNode.h"

// MRML includes
#include <vtkMRMLModelStorageNode.h>
#include <vtkMRMLScene.h>

// VTK includes
#include <vtkDataArray.h>
#include <vtkObjectFactory.h>
#include <vtkPointData.h>
#include <vtkPolyData.h>

// STD includes
#include <sstream>

//------------------------------------------------------------------------------
vtkMRMLNodeNewMacro(vtkMRMLParticlesNode);

//-----------------------------------------------------------------------------
vtkMRMLParticlesNode::vtkMRMLParticlesNode()
{
}

//-----------------------------------------------------------------------------
vtkMRMLParticlesNode::~vtkMRMLParticlesNode()
{
}

//----------------------------------------------------------------------------
void vtkMRMLParticlesNode::PrintSelf(ostream& os, vtkIndent indent)
{
  Superclass::PrintSelf(os,indent);
}

//----------------------------------------------------------------------------
vtkMRMLParticlesDisplayNode* vtkMRMLParticlesNode::GetParticlesDisplayNode()
{
  int nnodes = this->GetNumberOfDisplayNodes();
  vtkMRMLParticlesDisplayNode *node = NULL;
  for (int n=0; n<nnodes; n++)
    {
    node = vtkMRMLParticlesDisplayNode::SafeDownCast(this->GetNthDisplayNode(n));
    if (node)
      {
      break;
      }
    }
  return node;
}

//---------------------------------------------------------------------------
void vtkMRMLParticlesNode::CreateDefaultDisplayNodes()
{
  if (this->GetParticlesDisplayNode())
    {
    return;
    }
  vtkMRMLScene* scene = this->GetScene();
  if (!scene)
    {
    vtkErrorMacro("CreateDefaultDisplayNodes failed: the node is not in a scene");
    return;
    }
  vtkMRMLParticlesDisplayNode* displayNode = vtkMRMLParticlesDisplayNode::SafeDownCast(
    scene->AddNewNodeByClass("vtkMRMLParticlesDisplayNode"));
  if (!displayNode)
    {
    vtkErrorMacro("CreateDefaultDisplayNodes failed: vtkMRMLParticlesDisplayNode is not registered");
    return;
    }
  this->SetAndObserveDisplayNodeID(displayNode->GetID());

  std::vector<std::string> scalars;
  this->GetAvailableScalarNames(scalars);
  if (!scalars.empty())
    {
    displayNode->SetParticlesColorBy(scalars[0].c_str());
    }

  // The vector arrays are in the coordinate system of the file (see vtkMRMLParticlesDisplayNode)
  vtkMRMLModelStorageNode* storageNode = vtkMRMLModelStorageNode::SafeDownCast(this->GetStorageNode());
  if (storageNode)
    {
    displayNode->SetVectorsCoordinateSystem(storageNode->GetCoordinateSystem());
    }
}

//-----------------------------------------------------------------------------
void vtkMRMLParticlesNode::GetAvailableScalarNames(std::vector<std::string> &names)
{
  names.clear();
  vtkPolyData *poly = this->GetPolyData();
  if (poly == 0 || poly->GetPointData() == 0)
    {
    return;
    }

  for (int i=0; i<poly->GetPointData()->GetNumberOfArrays(); i++)
    {
    // GetArray() returns null for the arrays that are not numeric
    vtkDataArray* array = poly->GetPointData()->GetArray(i);
    if (array && array->GetNumberOfComponents() == 1)
      {
      if (poly->GetPointData()->GetArrayName(i))
        {
        names.push_back(std::string(poly->GetPointData()->GetArrayName(i)));
        }
      else
        {
        std::stringstream ss;
        ss << "Scalar " << i;
        names.push_back(ss.str());
        }
      }
    }
}
//-----------------------------------------------------------------------------
void vtkMRMLParticlesNode::getAvailableVectorNames(std::vector<std::string> &names)
{
  names.clear();
  vtkPolyData *poly = this->GetPolyData();
  if (poly == 0 || poly->GetPointData() == 0)
    {
    return;
    }

  for (int i=0; i<poly->GetPointData()->GetNumberOfArrays(); i++)
    {
    // GetArray() returns null for the arrays that are not numeric
    vtkDataArray* array = poly->GetPointData()->GetArray(i);
    if (array && array->GetNumberOfComponents() == 3)
      {
      if (poly->GetPointData()->GetArrayName(i))
        {
        names.push_back(std::string(poly->GetPointData()->GetArrayName(i)));
        }
      else
        {
        std::stringstream ss;
        ss << "Vector " << i;
        names.push_back(ss.str());
        }
      }
    }
}
