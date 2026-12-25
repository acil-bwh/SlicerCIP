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
  QVTK_OBJECT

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
  /// Create the output when a labelmap that was selected while it was empty gets its image
  void onInputImageChanged();
  /// Show the labels of the selected region and type
  void updateDisplay();

private:
  Q_DECLARE_PRIVATE(qSlicerRegionTypeModuleWidget);
  Q_DISABLE_COPY(qSlicerRegionTypeModuleWidget);

  /// Fill the lists of regions and types of the output.
  /// If showAll is false, select what the output shows and do not change its display.
  void updateRegionAndTypeLists(bool showAll);
  /// Get the output that belongs to a labelmap, or NULL if there is not any
  vtkMRMLRegionTypeNode* findRegionTypeNode(vtkMRMLLabelMapVolumeNode* labelMap);
  /// Link the labelmap to the output, and copy to it the image, the geometry and the transform of the labelmap.
  /// If the output has an image, only what has changed in the labelmap since the last copy is copied,
  /// to keep the changes that were made in the output. Return true if the image is copied.
  bool copyInputToRegionTypeNode(vtkMRMLLabelMapVolumeNode* labelMap);
  /// Set the output, show it in the widgets and make it the active labelmap. See updateRegionAndTypeLists()
  void setRegionTypeNode(vtkMRMLRegionTypeNode* node, bool showAll);

  vtkWeakPointer<vtkMRMLRegionTypeNode> regionTypeNode;
};

#endif
