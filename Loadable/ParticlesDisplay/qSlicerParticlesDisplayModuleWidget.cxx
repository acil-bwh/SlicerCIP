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
#include "qSlicerParticlesDisplayModuleWidget.h"
#include "ui_qSlicerParticlesDisplayModuleWidget.h"

// ParticlesDisplay includes
#include <vtkMRMLParticlesDisplayNode.h>
#include <vtkMRMLParticlesNode.h>
#include <vtkSlicerParticlesDisplayLogic.h>

//-----------------------------------------------------------------------------
/// \ingroup Slicer_QtModules_ExtensionTemplate
class qSlicerParticlesDisplayModuleWidgetPrivate: public Ui_qSlicerParticlesDisplayModuleWidget
{
  Q_DECLARE_PUBLIC(qSlicerParticlesDisplayModuleWidget);
protected:
  qSlicerParticlesDisplayModuleWidget* const q_ptr;
public:

  qSlicerParticlesDisplayModuleWidgetPrivate(qSlicerParticlesDisplayModuleWidget& object);
  ~qSlicerParticlesDisplayModuleWidgetPrivate();

  vtkSlicerParticlesDisplayLogic* logic() const;
};

//-----------------------------------------------------------------------------
// qSlicerParticlesDisplayModuleWidgetPrivate methods

//-----------------------------------------------------------------------------
qSlicerParticlesDisplayModuleWidgetPrivate::qSlicerParticlesDisplayModuleWidgetPrivate(qSlicerParticlesDisplayModuleWidget& object) : q_ptr(&object)
{
}

//-----------------------------------------------------------------------------
qSlicerParticlesDisplayModuleWidgetPrivate::~qSlicerParticlesDisplayModuleWidgetPrivate()
{
}

//-----------------------------------------------------------------------------
vtkSlicerParticlesDisplayLogic* qSlicerParticlesDisplayModuleWidgetPrivate::logic() const
{
  Q_Q(const qSlicerParticlesDisplayModuleWidget);
  return vtkSlicerParticlesDisplayLogic::SafeDownCast(q->logic());
}

//-----------------------------------------------------------------------------
// qSlicerParticlesDisplayModuleWidget methods

//-----------------------------------------------------------------------------
qSlicerParticlesDisplayModuleWidget::qSlicerParticlesDisplayModuleWidget(QWidget* _parent)
  : Superclass( _parent )
  , d_ptr( new qSlicerParticlesDisplayModuleWidgetPrivate(*this) )
{
}

//-----------------------------------------------------------------------------
qSlicerParticlesDisplayModuleWidget::~qSlicerParticlesDisplayModuleWidget()
{
}

//-----------------------------------------------------------------------------
void qSlicerParticlesDisplayModuleWidget::setup()
{
  Q_D(qSlicerParticlesDisplayModuleWidget);
  d->setupUi(this);

  this->Superclass::setup();

  d->ParticlesScaleSlider->setDecimals(1);
  d->ParticlesSizeSlider->setDecimals(1);

  // The index of each item is the value of the enum of vtkMRMLParticlesDisplayNode
  d->TypeComboBox->addItem("Airway");
  d->TypeComboBox->addItem("Vessels");
  d->TypeComboBox->addItem("Fissures");

  connect( d->InputModelComboBox, SIGNAL( currentNodeChanged(vtkMRMLNode*) ),
           this, SLOT( onInputChanged(vtkMRMLNode*) ) );
  connect( d->TypeComboBox, SIGNAL( currentIndexChanged(int) ), this, SLOT( onTypeChanged(int) ) );
  connect( d->GlyphTypeComboBox, SIGNAL( currentIndexChanged(int) ), this, SLOT( onGlyphTypeChanged(int) ) );
  connect( d->ColorComboBox, SIGNAL( currentIndexChanged(int) ), this, SLOT( onColorByChanged(int) ) );
  connect( d->ParticlesScaleSlider, SIGNAL( valueChanged(double) ), this, SLOT( onScaleChanged(double) ) );
  connect( d->ParticlesSizeSlider, SIGNAL( valueChanged(double) ), this, SLOT( onSizeChanged(double) ) );

  this->onInputChanged(d->InputModelComboBox->currentNode());
}

//-----------------------------------------------------------------------------
void qSlicerParticlesDisplayModuleWidget::onInputChanged(vtkMRMLNode* node)
{
  vtkMRMLParticlesNode* particlesNode = vtkMRMLParticlesNode::SafeDownCast(node);
  this->qvtkReconnect(particlesNode, vtkMRMLDisplayableNode::DisplayModifiedEvent, this, SLOT(updateWidgetFromMRML()));
  this->updateWidgetFromMRML();
}

//-----------------------------------------------------------------------------
void qSlicerParticlesDisplayModuleWidget::updateWidgetFromMRML()
{
  Q_D(qSlicerParticlesDisplayModuleWidget);
  vtkMRMLParticlesDisplayNode* displayNode = this->getParticlesDisplayNode();

  d->TypeComboBox->setEnabled(displayNode != nullptr);
  d->GlyphTypeComboBox->setEnabled(displayNode != nullptr);
  d->ColorComboBox->setEnabled(displayNode != nullptr);
  d->ParticlesScaleSlider->setEnabled(displayNode != nullptr);
  d->ParticlesSizeSlider->setEnabled(displayNode != nullptr);

  // Changing the widgets must not change the display node
  QSignalBlocker blockType(d->TypeComboBox);
  QSignalBlocker blockGlyph(d->GlyphTypeComboBox);
  QSignalBlocker blockColor(d->ColorComboBox);
  QSignalBlocker blockScale(d->ParticlesScaleSlider);
  QSignalBlocker blockSize(d->ParticlesSizeSlider);

  d->ColorComboBox->clear();
  if (!displayNode)
    {
    return;
    }

  std::vector<std::string> scalars;
  vtkMRMLParticlesNode::SafeDownCast(d->InputModelComboBox->currentNode())->GetAvailableScalarNames(scalars);
  for (size_t i = 0; i < scalars.size(); i++)
    {
    d->ColorComboBox->addItem(QString::fromStdString(scalars[i]));
    }
  // -1 (nothing selected) if the glyphs are not colored by any of the arrays
  d->ColorComboBox->setCurrentIndex(d->ColorComboBox->findText(QString::fromUtf8(displayNode->GetParticlesColorBy())));
  d->TypeComboBox->setCurrentIndex(displayNode->GetParticlesType());
  d->GlyphTypeComboBox->setCurrentIndex(displayNode->GetGlyphType());
  d->ParticlesScaleSlider->setValue(displayNode->GetScaleFactor());
  d->ParticlesSizeSlider->setValue(displayNode->GetParticleSize());
}

//-----------------------------------------------------------------------------
void qSlicerParticlesDisplayModuleWidget::onGlyphTypeChanged(int glyph)
{
  vtkMRMLParticlesDisplayNode* particlesDisplayNode = this->getParticlesDisplayNode();
  if (particlesDisplayNode)
    {
    particlesDisplayNode->SetGlyphType(glyph);
    }
}

//-----------------------------------------------------------------------------
void qSlicerParticlesDisplayModuleWidget::onColorByChanged(int index)
{
  Q_D(qSlicerParticlesDisplayModuleWidget);
  vtkMRMLParticlesDisplayNode* particlesDisplayNode = this->getParticlesDisplayNode();
  if (particlesDisplayNode && index >= 0)
    {
    // Copy of the text, because the combo box is filled again when the display node changes
    const QByteArray name = d->ColorComboBox->itemText(index).toUtf8();
    particlesDisplayNode->SetParticlesColorBy(name.constData());
    }
}

//-----------------------------------------------------------------------------
void qSlicerParticlesDisplayModuleWidget::onTypeChanged(int type)
{
  vtkMRMLParticlesDisplayNode* particlesDisplayNode = this->getParticlesDisplayNode();
  if (particlesDisplayNode)
    {
    particlesDisplayNode->SetParticlesType(type);
    }
}

//-----------------------------------------------------------------------------
void qSlicerParticlesDisplayModuleWidget::onScaleChanged(double value)
{
  vtkMRMLParticlesDisplayNode* particlesDisplayNode = this->getParticlesDisplayNode();
  if (particlesDisplayNode)
    {
    particlesDisplayNode->SetScaleFactor(value);
    }
}

//-----------------------------------------------------------------------------
void qSlicerParticlesDisplayModuleWidget::onSizeChanged(double value)
{
  vtkMRMLParticlesDisplayNode* particlesDisplayNode = this->getParticlesDisplayNode();
  if (particlesDisplayNode)
    {
    particlesDisplayNode->SetParticleSize(value);
    }
}

//-----------------------------------------------------------------------------
vtkMRMLParticlesDisplayNode* qSlicerParticlesDisplayModuleWidget::getParticlesDisplayNode()
{
  Q_D(qSlicerParticlesDisplayModuleWidget);
  vtkMRMLParticlesNode* particlesNode = vtkMRMLParticlesNode::SafeDownCast(d->InputModelComboBox->currentNode());
  return particlesNode ? particlesNode->GetParticlesDisplayNode() : nullptr;
}
