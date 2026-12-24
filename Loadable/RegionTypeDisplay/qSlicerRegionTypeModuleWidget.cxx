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

// Qt includes
#include <QSignalBlocker>

// SlicerQt includes
#include "qSlicerRegionTypeModuleWidget.h"
#include "ui_qSlicerRegionTypeModuleWidget.h"

// RegionType includes
#include <vtkMRMLRegionTypeDisplayNode.h>
#include <vtkMRMLRegionTypeNode.h>
#include <vtkSlicerRegionTypeLogic.h>

// MRML includes
#include <vtkMRMLLabelMapVolumeNode.h>
#include <vtkMRMLScene.h>
#include <vtkMRMLSelectionNode.h>

// VTK includes
#include <vtkImageData.h>
#include <vtkNew.h>

namespace
{
/// Role of the reference from the output to the labelmap that it comes from
const char* const InputReferenceRole = "inputLabelMap";
}

//-----------------------------------------------------------------------------
/// \ingroup Slicer_QtModules_ExtensionTemplate
class qSlicerRegionTypeModuleWidgetPrivate: public Ui_qSlicerRegionTypeModuleWidget
{
  Q_DECLARE_PUBLIC(qSlicerRegionTypeModuleWidget);
protected:
  qSlicerRegionTypeModuleWidget* const q_ptr;
public:

  qSlicerRegionTypeModuleWidgetPrivate(qSlicerRegionTypeModuleWidget& object);
  ~qSlicerRegionTypeModuleWidgetPrivate();

  vtkSlicerRegionTypeLogic* logic() const;
};

//-----------------------------------------------------------------------------
// qSlicerRegionTypeModuleWidgetPrivate methods

//-----------------------------------------------------------------------------
qSlicerRegionTypeModuleWidgetPrivate::qSlicerRegionTypeModuleWidgetPrivate(qSlicerRegionTypeModuleWidget& object) : q_ptr(&object)
{
}

//-----------------------------------------------------------------------------
qSlicerRegionTypeModuleWidgetPrivate::~qSlicerRegionTypeModuleWidgetPrivate()
{
}

//-----------------------------------------------------------------------------
vtkSlicerRegionTypeLogic* qSlicerRegionTypeModuleWidgetPrivate::logic() const
{
  Q_Q(const qSlicerRegionTypeModuleWidget);
  return vtkSlicerRegionTypeLogic::SafeDownCast(q->logic());
}

//-----------------------------------------------------------------------------
// qSlicerRegionTypeModuleWidget methods

//-----------------------------------------------------------------------------
qSlicerRegionTypeModuleWidget::qSlicerRegionTypeModuleWidget(QWidget* _parent)
  : Superclass( _parent )
  , d_ptr( new qSlicerRegionTypeModuleWidgetPrivate(*this) )
{
}

//-----------------------------------------------------------------------------
qSlicerRegionTypeModuleWidget::~qSlicerRegionTypeModuleWidget()
{
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::setup()
{
  Q_D(qSlicerRegionTypeModuleWidget);
  d->setupUi(this);

  this->Superclass::setup();

  connect( d->InputVolumeComboBox, SIGNAL( currentNodeChanged(vtkMRMLNode*) ),
           this, SLOT( onInputVolumeChanged(vtkMRMLNode*) ) );
  connect( d->OutputVolumeComboBox, SIGNAL( currentNodeChanged(vtkMRMLNode*) ),
           this, SLOT( onOutputVolumeChanged(vtkMRMLNode*) ) );
  connect( d->RegionLabelsComboBox, SIGNAL( currentIndexChanged(int) ), this, SLOT( updateDisplay() ) );
  connect( d->TypeLabelsComboBox, SIGNAL( currentIndexChanged(int) ), this, SLOT( updateDisplay() ) );
  connect( d->RegionTypeSlider, SIGNAL( valueChanged(int) ), this, SLOT( updateDisplay() ) );
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::updateRegionAndTypeLists()
{
  Q_D(qSlicerRegionTypeModuleWidget);
  {
  // updateDisplay() needs both lists
  QSignalBlocker blockRegions(d->RegionLabelsComboBox);
  QSignalBlocker blockTypes(d->TypeLabelsComboBox);
  d->RegionLabelsComboBox->clear();
  d->TypeLabelsComboBox->clear();
  if (this->regionTypeNode && this->regionTypeNode->GetRegionTypeDisplayNode())
    {
    // The data of each item are the value of the region or the type, or -1 for all of them
    d->RegionLabelsComboBox->addItem("ALL REGIONS", -1);
    const std::vector<std::string>& regions = this->regionTypeNode->GetAvailableRegionNames();
    for (size_t i = 0; i < regions.size(); i++)
      {
      d->RegionLabelsComboBox->addItem(QString::fromStdString(regions[i]), int(this->regionTypeNode->GetAvailableRegions()[i]));
      }
    d->TypeLabelsComboBox->addItem("ALL TYPES", -1);
    const std::vector<std::string>& types = this->regionTypeNode->GetAvailableTypeNames();
    for (size_t i = 0; i < types.size(); i++)
      {
      d->TypeLabelsComboBox->addItem(QString::fromStdString(types[i]), int(this->regionTypeNode->GetAvailableTypes()[i]));
      }
    }
  }
  this->updateDisplay();
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::onInputVolumeChanged(vtkMRMLNode* node)
{
  vtkMRMLLabelMapVolumeNode* labelMap = vtkMRMLLabelMapVolumeNode::SafeDownCast(node);
  this->qvtkReconnect(labelMap, vtkMRMLVolumeNode::ImageDataModifiedEvent, this, SLOT(onInputImageChanged()));
  if (!labelMap || !labelMap->GetScene() || !labelMap->GetImageData())
    {
    return;
    }

  // Each labelmap has its own output: the output of another labelmap is not overwritten
  vtkMRMLRegionTypeNode* outputNode = this->findRegionTypeNode(labelMap);
  if (!outputNode && this->regionTypeNode && !this->regionTypeNode->GetImageData())
    {
    outputNode = this->regionTypeNode;
    }
  if (!outputNode)
    {
    const std::string name = std::string(labelMap->GetName() ? labelMap->GetName() : "") + "_RegionType";
    vtkNew<vtkMRMLRegionTypeNode> newNode;
    newNode->SetName(name.c_str());
    // The node is linked before the selectors know about it
    newNode->SetNodeReferenceID(InputReferenceRole, labelMap->GetID());
    outputNode = vtkMRMLRegionTypeNode::SafeDownCast(labelMap->GetScene()->AddNode(newNode.GetPointer()));
    }
  this->regionTypeNode = outputNode;
  this->copyInputToRegionTypeNode(labelMap);
  this->setRegionTypeNode(outputNode);
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::onInputImageChanged()
{
  Q_D(qSlicerRegionTypeModuleWidget);
  vtkMRMLLabelMapVolumeNode* labelMap = vtkMRMLLabelMapVolumeNode::SafeDownCast(d->InputVolumeComboBox->currentNode());
  if (labelMap && !this->findRegionTypeNode(labelMap))
    {
    this->onInputVolumeChanged(labelMap);
    }
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::onOutputVolumeChanged(vtkMRMLNode* node)
{
  Q_D(qSlicerRegionTypeModuleWidget);
  vtkMRMLRegionTypeNode* outputNode = vtkMRMLRegionTypeNode::SafeDownCast(node);
  this->regionTypeNode = outputNode;
  if (outputNode && !outputNode->GetImageData())
    {
    // New node
    this->copyInputToRegionTypeNode(vtkMRMLLabelMapVolumeNode::SafeDownCast(d->InputVolumeComboBox->currentNode()));
    }
  this->setRegionTypeNode(outputNode);
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::updateDisplay()
{
  Q_D(qSlicerRegionTypeModuleWidget);

  vtkMRMLRegionTypeDisplayNode* displayNode = this->regionTypeNode ? this->regionTypeNode->GetRegionTypeDisplayNode() : 0;
  if (!displayNode || d->RegionLabelsComboBox->currentIndex() < 0 || d->TypeLabelsComboBox->currentIndex() < 0)
    {
    return;
    }

  const int region = d->RegionLabelsComboBox->currentData().toInt();
  const int type = d->TypeLabelsComboBox->currentData().toInt();
  const double colorBlend = d->RegionTypeSlider->value()/100.0;
  if (region < 0 && type < 0)
    {
    displayNode->ShowAllRegionTypes(this->regionTypeNode, colorBlend);
    }
  else if (region < 0)
    {
    displayNode->ShowAllRegions(this->regionTypeNode, type, colorBlend);
    }
  else if (type < 0)
    {
    displayNode->ShowAllTypes(this->regionTypeNode, region, colorBlend);
    }
  else
    {
    displayNode->ShowSelectedRegionType(this->regionTypeNode, region, type, colorBlend);
    }
}

//-----------------------------------------------------------------------------
vtkMRMLRegionTypeNode* qSlicerRegionTypeModuleWidget::findRegionTypeNode(vtkMRMLLabelMapVolumeNode* labelMap)
{
  // The current output has priority over other outputs of the same labelmap
  if (this->regionTypeNode && this->regionTypeNode->GetNodeReference(InputReferenceRole) == labelMap)
    {
    return this->regionTypeNode;
    }
  std::vector<vtkMRMLNode*> nodes;
  labelMap->GetScene()->GetNodesByClass("vtkMRMLRegionTypeNode", nodes);
  for (size_t i = 0; i < nodes.size(); i++)
    {
    if (nodes[i]->GetNodeReference(InputReferenceRole) == labelMap)
      {
      return vtkMRMLRegionTypeNode::SafeDownCast(nodes[i]);
      }
    }
  return 0;
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::copyInputToRegionTypeNode(vtkMRMLLabelMapVolumeNode* labelMap)
{
  if (!labelMap || !labelMap->GetImageData() || !this->regionTypeNode || this->regionTypeNode == labelMap)
    {
    return;
    }
  vtkNew<vtkImageData> imageData;
  imageData->DeepCopy( labelMap->GetImageData() );
  this->regionTypeNode->SetNodeReferenceID(InputReferenceRole, labelMap->GetID());
  this->regionTypeNode->CopyOrientation(labelMap);
  this->regionTypeNode->SetAndObserveTransformNodeID(labelMap->GetTransformNodeID());
  this->regionTypeNode->SetAndObserveImageData( imageData.GetPointer() );
  // It must not have the display and storage nodes of the input: saving it would replace the file of the input
  this->regionTypeNode->CreateDefaultDisplayNodes();
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::setRegionTypeNode(vtkMRMLRegionTypeNode* node)
{
  Q_D(qSlicerRegionTypeModuleWidget);
  this->regionTypeNode = node;
  {
  QSignalBlocker blockOutput(d->OutputVolumeComboBox);
  d->OutputVolumeComboBox->setCurrentNode(node);
  }
  this->updateRegionAndTypeLists();
  if (!node || !node->GetScene())
    {
    return;
    }

  // make output node active label map node
  vtkMRMLSelectionNode* selectionNode = vtkMRMLSelectionNode::SafeDownCast(
    node->GetScene()->GetFirstNodeByClass("vtkMRMLSelectionNode"));
  if (selectionNode)
    {
    selectionNode->SetReferenceActiveLabelVolumeID(node->GetID());
    selectionNode->Modified();
    }
}
