/*==============================================================================

  Program: 3D Slicer

  Copyright (c) Kitware Inc.

  See COPYRIGHT.txt
  or http://www.slicer.org/copyright/copyright.txt for details.

  Unless required by applicable law or agreed to in writing, software
  distributed under the License is distributed on an "AS IS" BASIS,
  WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
  See the License for the specific language governing permissions and
  limitations under the License.

  This file was originally developed by Julien Finet, Kitware Inc.
  and was partially funded by NIH grant 3P41RR013218-12S1

==============================================================================*/

// Qt includes
#include <QDebug>
#include <QDir>

// SlicerQt includes
#include "qSlicerParticlesReader.h"

// Logic includes
#include "vtkSlicerParticlesDisplayLogic.h"

// MRML includes
#include <vtkMRMLMessageCollection.h>
#include <vtkMRMLParticlesNode.h>
#include <vtkMRMLScene.h>

// VTK includes
#include <vtkSmartPointer.h>

//-----------------------------------------------------------------------------
class qSlicerParticlesReaderPrivate
{
public:
  vtkSmartPointer<vtkSlicerParticlesDisplayLogic> ParticlesDisplayLogic;
};

//-----------------------------------------------------------------------------
qSlicerParticlesReader::qSlicerParticlesReader(
  vtkSlicerParticlesDisplayLogic* _ParticlesDisplayLogic, QObject* _parent)
  : Superclass(_parent)
  , d_ptr(new qSlicerParticlesReaderPrivate)
{
  this->setParticlesDisplayLogic(_ParticlesDisplayLogic);
}

//-----------------------------------------------------------------------------
qSlicerParticlesReader::~qSlicerParticlesReader()
{
}

//-----------------------------------------------------------------------------
void qSlicerParticlesReader::setParticlesDisplayLogic(vtkSlicerParticlesDisplayLogic* newParticlesDisplayLogic)
{
  Q_D(qSlicerParticlesReader);
  d->ParticlesDisplayLogic = newParticlesDisplayLogic;
}

//-----------------------------------------------------------------------------
vtkSlicerParticlesDisplayLogic* qSlicerParticlesReader::particlesDisplayLogic()const
{
  Q_D(const qSlicerParticlesReader);
  return d->ParticlesDisplayLogic;
}

//-----------------------------------------------------------------------------
QString qSlicerParticlesReader::description()const
{
  return "Particles";
}

//-----------------------------------------------------------------------------
qSlicerIO::IOFileType qSlicerParticlesReader::fileType()const
{
  return QString("ParticlesFile");
}

//-----------------------------------------------------------------------------
QStringList qSlicerParticlesReader::extensions()const
{
  return QStringList() << "Particles (*.vtk *.vtp)";
}

//-----------------------------------------------------------------------------
double qSlicerParticlesReader::canLoadFileConfidence(const QString& file)const
{
  // Other readers return 0.5 or more for the extensions that they support
  return this->Superclass::canLoadFileConfidence(file) > 0.0 ? 0.3 : 0.0;
}

//-----------------------------------------------------------------------------
bool qSlicerParticlesReader::load(const IOProperties& properties)
{
  Q_D(qSlicerParticlesReader);
  this->setLoadedNodes(QStringList());

  QString fileName = properties["fileName"].toString();
  if (fileName.isEmpty() || !d->ParticlesDisplayLogic)
    {
    qCritical() << Q_FUNC_INFO << "failed: there is no file name or logic";
    return false;
    }

  QStringList fileNames;
  if (properties.contains("suffix"))
    {
    QStringList suffixList = properties["suffix"].toStringList();
    suffixList.removeDuplicates();
    // here filename describes a directory
    QDir dir(fileName);
    // suffix should be of style: *.vtk
    foreach(const QString& file, dir.entryList(suffixList, QDir::Files))
      {
      fileNames << dir.filePath(file);
      }
    }
  else
    {
    fileNames << fileName;
    }

  QStringList nodes;
  foreach(const QString& file, fileNames)
    {
    vtkMRMLParticlesNode* node = d->ParticlesDisplayLogic->AddParticlesNode(file.toUtf8().constData(), this->userMessages());
    if (node)
      {
      if (properties.contains("name"))
        {
        std::string uname = this->mrmlScene()->GetUniqueNameByString(
          properties["name"].toString().toUtf8().constData());
        node->SetName(uname.c_str());
        }
      nodes << node->GetID();
      }
    }
  this->setLoadedNodes(nodes);

  return nodes.size() > 0;
}
