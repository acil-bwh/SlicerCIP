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

// .NAME vtkSlicerParticlesDisplayLogic - slicer logic class of the ParticlesDisplay module
// .SECTION Description
// This class registers the MRML nodes of the module and reads the files with particles

#ifndef __vtkSlicerParticlesDisplayLogic_h
#define __vtkSlicerParticlesDisplayLogic_h

// Slicer includes
#include "vtkSlicerModuleLogic.h"

#include "vtkSlicerParticlesDisplayModuleLogicExport.h"

class vtkMRMLMessageCollection;
class vtkMRMLParticlesNode;

/// \ingroup Slicer_QtModules_ExtensionTemplate
class VTK_SLICER_PARTICLESDISPLAY_MODULE_LOGIC_EXPORT vtkSlicerParticlesDisplayLogic :
  public vtkSlicerModuleLogic
{
public:

  static vtkSlicerParticlesDisplayLogic *New();
  vtkTypeMacro(vtkSlicerParticlesDisplayLogic, vtkSlicerModuleLogic);
  void PrintSelf(ostream& os, vtkIndent indent) override;

  // Description:
  // Create new mrml particles node and read its polydata from a specified file.
  // Also create the node for its display.
  // The errors found while reading are added to userMessages, if it is given.
  vtkMRMLParticlesNode* AddParticlesNode (const char* filename, vtkMRMLMessageCollection* userMessages = nullptr);

protected:
  vtkSlicerParticlesDisplayLogic();
  virtual ~vtkSlicerParticlesDisplayLogic();

  /// Register MRML Node classes to Scene. Gets called automatically when the MRMLScene is attached to this logic class.
  virtual void RegisterNodes() override;

private:

  vtkSlicerParticlesDisplayLogic(const vtkSlicerParticlesDisplayLogic&); // Not implemented
  void operator=(const vtkSlicerParticlesDisplayLogic&);               // Not implemented
};

#endif
