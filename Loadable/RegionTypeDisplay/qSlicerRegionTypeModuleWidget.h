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

#ifndef __qSlicerRegionTypeModuleWidget_h
#define __qSlicerRegionTypeModuleWidget_h

// SlicerQt includes
#include "qSlicerAbstractModuleWidget.h"

#include "qSlicerRegionTypeModuleExport.h"

// VTK includes
#include <vtkWeakPointer.h>

class qSlicerRegionTypeModuleWidgetPrivate;
class vtkMRMLNode;
class vtkMRMLLabelMapVolumeNode;
class vtkMRMLRegionTypeNode;

/// \ingroup Slicer_QtModules_ExtensionTemplate
class Q_SLICER_QTMODULES_REGIONTYPE_EXPORT qSlicerRegionTypeModuleWidget :
  public qSlicerAbstractModuleWidget
{
  Q_OBJECT

public:

  typedef qSlicerAbstractModuleWidget Superclass;
  qSlicerRegionTypeModuleWidget(QWidget *parent=0);
  virtual ~qSlicerRegionTypeModuleWidget();

protected:
  QScopedPointer<qSlicerRegionTypeModuleWidgetPrivate> d_ptr;

  virtual void setup() override;

protected slots:
  void onInputVolumeChanged(vtkMRMLNode*);
  void onOutputVolumeChanged(vtkMRMLNode*);
  /// Show the labels of the selected region and type
  void updateDisplay();

private:
  Q_DECLARE_PRIVATE(qSlicerRegionTypeModuleWidget);
  Q_DISABLE_COPY(qSlicerRegionTypeModuleWidget);

  /// Fill the lists of regions and types of the output
  void updateRegionAndTypeLists();
  void createRegionTypeNode(vtkMRMLLabelMapVolumeNode* scalarVolume);
  void updateRegionTypeNode(vtkMRMLLabelMapVolumeNode* scalarVolume);

  vtkWeakPointer<vtkMRMLRegionTypeNode> regionTypeNode;
};

#endif
