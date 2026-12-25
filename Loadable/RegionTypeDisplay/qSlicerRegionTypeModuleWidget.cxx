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
#include <vtkMRMLTransformNode.h>

// VTK includes
#include <vtkDataArray.h>
#include <vtkImageData.h>
#include <vtkMatrix4x4.h>
#include <vtkNew.h>
#include <vtkPointData.h>
#include <vtkType.h>

// STD includes
#include <cmath>
#include <iomanip>
#include <sstream>
#include <string>

namespace
{
/// Role of the reference from the output to the labelmap that it comes from
const char* const InputReferenceRole = "inputLabelMap";
/// Transform, image and geometry of the labelmap when it was copied to the output. They are saved in the scene.
const char* const InputTransformReferenceRole = "inputLabelMapTransform";
const char* const InputImageAttribute = "RegionType.InputImage";
const char* const InputGeometryAttribute = "RegionType.InputGeometry";

//-----------------------------------------------------------------------------
/// FNV-1a hash of the values. It does not depend on the type of the voxels, which may change in a file.
template <class T>
vtkTypeUInt64 HashValues(const T* values, vtkIdType numberOfValues)
{
  vtkTypeUInt64 hash = 14695981039346656037ULL;
  for (vtkIdType i = 0; i < numberOfValues; i++)
    {
    hash = (hash ^ static_cast<vtkTypeUInt64>(static_cast<vtkTypeInt64>(values[i]))) * 1099511628211ULL;
    }
  return hash;
}

//-----------------------------------------------------------------------------
/// Text that identifies the dimensions and the voxels of an image
std::string GetImageText(vtkImageData* image)
{
  int dimensions[3];
  image->GetDimensions(dimensions);
  vtkTypeUInt64 hash = 0;
  vtkDataArray* scalars = image->GetPointData()->GetScalars();
  if (scalars)
    {
    switch (scalars->GetDataType())
      {
      vtkTemplateMacro(hash = HashValues(static_cast<const VTK_TT*>(scalars->GetVoidPointer(0)), scalars->GetNumberOfValues()));
      }
    }
  std::ostringstream text;
  text << dimensions[0] << " " << dimensions[1] << " " << dimensions[2] << " " << std::hex << hash;
  return text.str();
}

//-----------------------------------------------------------------------------
std::string GetGeometryText(vtkMatrix4x4* matrix)
{
  std::ostringstream text;
  text << std::setprecision(17);
  for (int i = 0; i < 16; i++)
    {
    text << (i > 0 ? " " : "") << matrix->GetElement(i / 4, i % 4);
    }
  return text.str();
}

//-----------------------------------------------------------------------------
/// The tolerance is for the rounding of the files
bool IsSameGeometry(const char* text, vtkMatrix4x4* matrix)
{
  std::istringstream values(text);
  for (int i = 0; i < 16; i++)
    {
    double value = 0;
    if (!(values >> value) || std::fabs(value - matrix->GetElement(i / 4, i % 4)) > 1e-4)
      {
      return false;
      }
    }
  return true;
}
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
void qSlicerRegionTypeModuleWidget::updateRegionAndTypeLists(bool showAll)
{
  Q_D(qSlicerRegionTypeModuleWidget);
  vtkMRMLRegionTypeDisplayNode* displayNode = this->regionTypeNode ? this->regionTypeNode->GetRegionTypeDisplayNode() : 0;
  {
  // updateDisplay() needs both lists
  QSignalBlocker blockRegions(d->RegionLabelsComboBox);
  QSignalBlocker blockTypes(d->TypeLabelsComboBox);
  QSignalBlocker blockSlider(d->RegionTypeSlider);
  d->RegionLabelsComboBox->clear();
  d->TypeLabelsComboBox->clear();
  if (displayNode)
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
    if (!showAll)
      {
      const int regionIndex = d->RegionLabelsComboBox->findData(displayNode->GetShownRegion());
      const int typeIndex = d->TypeLabelsComboBox->findData(displayNode->GetShownType());
      d->RegionTypeSlider->setValue(qRound(displayNode->GetShownColorBlend() * 100));
      if (regionIndex >= 0 && typeIndex >= 0)
        {
        d->RegionLabelsComboBox->setCurrentIndex(regionIndex);
        d->TypeLabelsComboBox->setCurrentIndex(typeIndex);
        }
      else
        {
        // The output does not have the selected region or type any more
        showAll = true;
        }
      }
    }
  }
  if (showAll)
    {
    this->updateDisplay();
    }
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
  const bool copied = this->copyInputToRegionTypeNode(labelMap);
  this->setRegionTypeNode(outputNode, copied);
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
  bool copied = false;
  if (outputNode && !outputNode->GetImageData())
    {
    // New node
    copied = this->copyInputToRegionTypeNode(vtkMRMLLabelMapVolumeNode::SafeDownCast(d->InputVolumeComboBox->currentNode()));
    }
  this->setRegionTypeNode(outputNode, copied);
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
bool qSlicerRegionTypeModuleWidget::copyInputToRegionTypeNode(vtkMRMLLabelMapVolumeNode* labelMap)
{
  if (!labelMap || !labelMap->GetImageData() || !this->regionTypeNode || this->regionTypeNode == labelMap)
    {
    return false;
    }
  const std::string imageText = GetImageText(labelMap->GetImageData());
  vtkNew<vtkMatrix4x4> ijkToRAS;
  labelMap->GetIJKToRASMatrix(ijkToRAS);
  const char* copiedImage = this->regionTypeNode->GetAttribute(InputImageAttribute);
  const char* copiedGeometry = this->regionTypeNode->GetAttribute(InputGeometryAttribute);

  const bool copyImage = !this->regionTypeNode->GetImageData() || (copiedImage && imageText != copiedImage);
  const bool copyGeometry = copyImage || (copiedGeometry && !IsSameGeometry(copiedGeometry, ijkToRAS));
  const bool copyTransform = copyImage || (copiedImage &&
    this->regionTypeNode->GetNodeReference(InputTransformReferenceRole) != labelMap->GetParentTransformNode());

  this->regionTypeNode->SetNodeReferenceID(InputReferenceRole, labelMap->GetID());
  this->regionTypeNode->SetNodeReferenceID(InputTransformReferenceRole, labelMap->GetTransformNodeID());
  this->regionTypeNode->SetAttribute(InputImageAttribute, imageText.c_str());
  this->regionTypeNode->SetAttribute(InputGeometryAttribute, GetGeometryText(ijkToRAS).c_str());
  if (copyGeometry)
    {
    this->regionTypeNode->CopyOrientation(labelMap);
    }
  if (copyTransform)
    {
    this->regionTypeNode->SetAndObserveTransformNodeID(labelMap->GetTransformNodeID());
    }
  if (copyImage)
    {
    vtkNew<vtkImageData> imageData;
    imageData->DeepCopy( labelMap->GetImageData() );
    this->regionTypeNode->SetAndObserveImageData( imageData.GetPointer() );
    }
  // It must not have the display and storage nodes of the input: saving it would replace the file of the input
  this->regionTypeNode->CreateDefaultDisplayNodes();
  return copyImage;
}

//-----------------------------------------------------------------------------
void qSlicerRegionTypeModuleWidget::setRegionTypeNode(vtkMRMLRegionTypeNode* node, bool showAll)
{
  Q_D(qSlicerRegionTypeModuleWidget);
  this->regionTypeNode = node;
  {
  QSignalBlocker blockOutput(d->OutputVolumeComboBox);
  d->OutputVolumeComboBox->setCurrentNode(node);
  }
  this->updateRegionAndTypeLists(showAll);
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
