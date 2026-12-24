/*==============================================================================

  Program: 3D Slicer

  Portions (c) Copyright Brigham and Women's Hospital (BWH) All Rights Reserved.

  See COPYRIGHT.txt
  or http://www.slicer.org/copyright/copyright.txt for details.

  Unless required by applicable law or agreed to in writing, software
  distributed under the License is distributed on an "AS IS" BASIS,
  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
  See the License for the specific language governing permissions and
  limitations under the License.

==============================================================================*/

// ParticlesDisplay Logic includes
#include "vtkSlicerParticlesDisplayLogic.h"

// ParticlesDisplay MRML includes
#include <vtkMRMLParticlesNode.h>
#include <vtkMRMLParticlesDisplayNode.h>

// MRML includes
#include <vtkMRMLMessageCollection.h>
#include <vtkMRMLModelStorageNode.h>
#include <vtkMRMLScene.h>

// VTK includes
#include <vtkNew.h>
#include <vtkObjectFactory.h>

// ITK includes
#include <itksys/SystemTools.hxx>

//----------------------------------------------------------------------------
vtkStandardNewMacro(vtkSlicerParticlesDisplayLogic);

//----------------------------------------------------------------------------
vtkSlicerParticlesDisplayLogic::vtkSlicerParticlesDisplayLogic()
{
}

//----------------------------------------------------------------------------
vtkSlicerParticlesDisplayLogic::~vtkSlicerParticlesDisplayLogic()
{
}

//----------------------------------------------------------------------------
void vtkSlicerParticlesDisplayLogic::PrintSelf(ostream& os, vtkIndent indent)
{
  this->Superclass::PrintSelf(os, indent);
  os << indent << "vtkSlicerParticlesDisplayLogic:             " << this->GetClassName() << "\n";
}

//-----------------------------------------------------------------------------
void vtkSlicerParticlesDisplayLogic::RegisterNodes()
{
  if(!this->GetMRMLScene())
  {
    return;
  }
  this->GetMRMLScene()->RegisterNodeClass(vtkNew<vtkMRMLParticlesNode>().GetPointer());
  this->GetMRMLScene()->RegisterNodeClass(vtkNew<vtkMRMLParticlesDisplayNode>().GetPointer());
}

//----------------------------------------------------------------------------
vtkMRMLParticlesNode* vtkSlicerParticlesDisplayLogic::AddParticlesNode (const char* filename, vtkMRMLMessageCollection* userMessages)
{
  vtkMRMLScene* scene = this->GetMRMLScene();
  if (!scene || !filename)
    {
    vtkErrorMacro("AddParticlesNode failed: invalid scene or file name");
    return 0;
    }

  // Read the file before adding anything to the scene
  vtkNew<vtkMRMLParticlesNode> particlesNode;
  vtkNew<vtkMRMLModelStorageNode> storageNode;
  storageNode->SetFileName(filename);
  const int read = storageNode->ReadData(particlesNode.GetPointer());
  if (userMessages)
    {
    userMessages->AddMessages(storageNode->GetUserMessages());
    }
  if (!read || !particlesNode->GetPolyData())
    {
    vtkErrorMacro("Couldn't read particles from file: " << filename);
    return 0;
    }

  std::string name = itksys::SystemTools::GetFilenameWithoutExtension(filename);
  particlesNode->SetName(scene->GetUniqueNameByString(name.c_str()));

  scene->SaveStateForUndo();
  scene->AddNode(storageNode.GetPointer());
  scene->AddNode(particlesNode.GetPointer());
  particlesNode->SetAndObserveStorageNodeID(storageNode->GetID());
  particlesNode->CreateDefaultDisplayNodes();
  return particlesNode.GetPointer();
}
