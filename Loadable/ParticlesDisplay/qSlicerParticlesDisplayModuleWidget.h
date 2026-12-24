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

#ifndef __qSlicerParticlesDisplayModuleWidget_h
#define __qSlicerParticlesDisplayModuleWidget_h

// SlicerQt includes
#include "qSlicerAbstractModuleWidget.h"

#include "qSlicerParticlesDisplayModuleExport.h"

class qSlicerParticlesDisplayModuleWidgetPrivate;
class vtkMRMLNode;
class vtkMRMLParticlesDisplayNode;

/// \ingroup Slicer_QtModules_ExtensionTemplate
class Q_SLICER_QTMODULES_PARTICLESDISPLAY_EXPORT qSlicerParticlesDisplayModuleWidget :
  public qSlicerAbstractModuleWidget
{
  Q_OBJECT
  QVTK_OBJECT

public:

  typedef qSlicerAbstractModuleWidget Superclass;
  qSlicerParticlesDisplayModuleWidget(QWidget *parent=0);
  virtual ~qSlicerParticlesDisplayModuleWidget();

protected:
  QScopedPointer<qSlicerParticlesDisplayModuleWidgetPrivate> d_ptr;

  virtual void setup() override;
  vtkMRMLParticlesDisplayNode* getParticlesDisplayNode();

protected slots:
  void onInputChanged(vtkMRMLNode*);
  void onTypeChanged(int);
  void onGlyphTypeChanged(int);
  void onColorByChanged(int);
  void onScaleChanged(double);
  void onSizeChanged(double);
  /// Show the properties of the display node of the selected particles
  void updateWidgetFromMRML();

private:
  Q_DECLARE_PRIVATE(qSlicerParticlesDisplayModuleWidget);
  Q_DISABLE_COPY(qSlicerParticlesDisplayModuleWidget);
};

#endif
