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
#include <vtkMRMLStorageNode.h>

// VTK includes
#include <vtkImageData.h>
#include <vtkNew.h>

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
  Q_D(qSlicerRegionTypeModuleWidget);
  Q_ASSERT(d->InputVolumeComboBox);

  if( node == 0)
    {
    return;
    }

  vtkMRMLLabelMapVolumeNode* scalarNode = vtkMRMLLabelMapVolumeNode::SafeDownCast( node );

  if (this->regionTypeNode == 0)
    {
    this->createRegionTypeNode(scalarNode);
    //d->OutputVolumeComboBox->setCurrentNode(this->regionTypeNode);
    }
  else
    {
    this->updateRegionTypeNode(scalarNode);
    }

  this->updateRegionAndTypeLists();
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::onOutputVolumeChanged(vtkMRMLNode* node)
{
  Q_D(qSlicerRegionTypeModuleWidget);
  Q_ASSERT(d->OutputVolumeComboBox);

  if( node == 0)
    {
    return;
    }

  vtkMRMLRegionTypeNode* regionTypeNode = vtkMRMLRegionTypeNode::SafeDownCast( node );

  this->regionTypeNode = regionTypeNode;

  if (this->regionTypeNode && vtkMRMLLabelMapVolumeNode::SafeDownCast(d->InputVolumeComboBox->currentNode()))
    {
    this->regionTypeNode->CopyOrientation(vtkMRMLLabelMapVolumeNode::SafeDownCast(d->InputVolumeComboBox->currentNode()));
    }

  this->updateRegionTypeNode(vtkMRMLLabelMapVolumeNode::SafeDownCast(d->InputVolumeComboBox->currentNode()));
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
void qSlicerRegionTypeModuleWidget::createRegionTypeNode(vtkMRMLLabelMapVolumeNode* scalarVolume)
{
  if (scalarVolume == 0)
    {
    this->regionTypeNode  = 0;
    return;
    }

  vtkMRMLScene *scene = scalarVolume->GetScene();

  this->regionTypeNode = vtkMRMLRegionTypeNode::New();
	this->regionTypeNode->CopyWithScene(scalarVolume);

  std::string name;
  if (scalarVolume->GetName())
    {
    name = std::string(scalarVolume->GetName());
    }
  name += "_RegionType";
	this->regionTypeNode->SetName( name.c_str() );
  scene->AddNode(this->regionTypeNode);
  this->regionTypeNode->Delete();

  this->updateRegionTypeNode(scalarVolume);
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::updateRegionTypeNode(vtkMRMLLabelMapVolumeNode* scalarVolume)
{
  if (scalarVolume == 0 || this->regionTypeNode == 0)
    {
    return;
    }

  vtkMRMLScene *scene = scalarVolume->GetScene();

  if (scalarVolume->GetImageData())
    {
    vtkNew<vtkImageData> imageData;
    imageData->DeepCopy( scalarVolume->GetImageData() );
    this->regionTypeNode->SetAndObserveImageData( imageData.GetPointer() );
    }

  if (this->regionTypeNode->GetStorageNode() == 0 )
    {
    vtkMRMLStorageNode *storageNode = this->regionTypeNode->CreateDefaultStorageNode();
    scene->AddNode(storageNode);
	  this->regionTypeNode->SetAndObserveStorageNodeID( storageNode->GetID() );
    storageNode->Delete();
    }

  this->regionTypeNode->CreateDefaultDisplayNodes();

  // make output node active label map node
  std::vector<vtkMRMLNode *> nodes;
  this->regionTypeNode->GetScene()->GetNodesByClass("vtkMRMLSelectionNode", nodes);
  if (nodes.size() > 0)
    {
    vtkMRMLSelectionNode *selectionNode = vtkMRMLSelectionNode::SafeDownCast(nodes[0]);
    selectionNode->SetReferenceActiveLabelVolumeID(this->regionTypeNode->GetID());
    selectionNode->Modified();
    }
}

