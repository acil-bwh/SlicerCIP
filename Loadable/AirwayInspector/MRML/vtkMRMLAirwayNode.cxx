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

// MRML includes
#include "vtkMRMLAirwayNode.h"

// Slicer MRML includes
#include "vtkMRMLScene.h"
#include "vtkMRMLScalarVolumeNode.h"

// VTK includes
#include <vtkObjectFactory.h>
#include <vtkSmartPointer.h>
#include <vtkPointData.h>
#include <vtkPolyData.h>
#include <vtkDoubleArray.h>
#include <vtkEllipseFitting.h>

// STD includes
#include <sstream>

//----------------------------------------------------------------------------
namespace
{
template <class T> void SetResult(std::map<int, vtkSmartPointer<T> >& results, int methodName, T* value)
{
  if (value)
    {
    results[methodName] = value;
    }
  else
    {
    results.erase(methodName);
    }
}

template <class T> T* GetResult(std::map<int, vtkSmartPointer<T> >& results, int methodName)
{
  typename std::map<int, vtkSmartPointer<T> >::iterator it = results.find(methodName);
  return (it == results.end()) ? 0 : it->second.GetPointer();
}
}

vtkMRMLNodeNewMacro(vtkMRMLAirwayNode);

//----------------------------------------------------------------------------
vtkMRMLAirwayNode::vtkMRMLAirwayNode()
{
  XYZ[0] = 0;
  XYZ[1] = 0;
  XYZ[2] = 0;
  CenterXYZ[0] = 0;
  CenterXYZ[1] = 0;
  CenterXYZ[2] = 0;
  XAxis[0] = 0;
  XAxis[1] = 0;
  XAxis[2] = 0;
  YAxis[0] = 0;
  YAxis[1] = 0;
  YAxis[2] = 0;
  ZAxis[0] = 0;
  ZAxis[1] = 0;
  ZAxis[2] = 0;

  this->Ellipse = vtkDoubleArray::New();

  AirwayImage = 0;
  InnerContour = 0;
  OuterContour = 0;

  this->Method = 1;
  this->AxisMode = HESSIAN;
  this->Reformat = 0;
  this->Threshold = -850;
  this->ComputeCenter = 1;
  this->RefineCenter = 1;

  this->AirBaselineIntensity = -1024;

  this->SegmentPercentage = 0.5;
  this->Resolution = 0.1;

  this->Reconstruction = SMOOTH;

  this->AirwayImagePrefix= NULL;
  this->SaveAirwayImage=0;
}

//----------------------------------------------------------------------------
vtkMRMLAirwayNode::~vtkMRMLAirwayNode()
{
  this->SetAirwayImagePrefix(NULL);
  this->SetAirwayImage(NULL);
  this->SetInnerContour(NULL);
  this->SetOuterContour(NULL);
  this->Ellipse->Delete();
}

//----------------------------------------------------------------------------
void vtkMRMLAirwayNode::WriteXML(ostream& of, int nIndent)
{
  Superclass::WriteXML(of,nIndent);

  vtkMRMLWriteXMLBeginMacro(of);
  vtkMRMLWriteXMLFloatMacro(threshold, Threshold);
  vtkMRMLWriteXMLVectorMacro(xyz, XYZ, double, 3);
  vtkMRMLWriteXMLVectorMacro(centerxyz, CenterXYZ, double, 3);
  vtkMRMLWriteXMLVectorMacro(xaxis, XAxis, double, 3);
  vtkMRMLWriteXMLVectorMacro(yaxis, YAxis, double, 3);
  vtkMRMLWriteXMLVectorMacro(zaxis, ZAxis, double, 3);
  vtkMRMLWriteXMLIntMacro(method, Method);
  vtkMRMLWriteXMLIntMacro(axisMode, AxisMode);
  vtkMRMLWriteXMLIntMacro(reformat, Reformat);
  vtkMRMLWriteXMLIntMacro(computeCenter, ComputeCenter);
  vtkMRMLWriteXMLIntMacro(refineCenter, RefineCenter);
  vtkMRMLWriteXMLFloatMacro(airBaselineIntensity, AirBaselineIntensity);
  vtkMRMLWriteXMLFloatMacro(segmentPercentage, SegmentPercentage);
  vtkMRMLWriteXMLFloatMacro(resolution, Resolution);
  vtkMRMLWriteXMLIntMacro(reconstruction, Reconstruction);
  vtkMRMLWriteXMLStringMacro(airwayImagePrefix, AirwayImagePrefix);
  vtkMRMLWriteXMLIntMacro(saveAirwayImage, SaveAirwayImage);
  vtkMRMLWriteXMLEndMacro();
}

//----------------------------------------------------------------------------
void vtkMRMLAirwayNode::ReadXMLAttributes(const char** atts)
{
  MRMLNodeModifyBlocker blocker(this);

  Superclass::ReadXMLAttributes(atts);

  vtkMRMLReadXMLBeginMacro(atts);
  vtkMRMLReadXMLFloatMacro(threshold, Threshold);
  vtkMRMLReadXMLVectorMacro(xyz, XYZ, double, 3);
  vtkMRMLReadXMLVectorMacro(centerxyz, CenterXYZ, double, 3);
  vtkMRMLReadXMLVectorMacro(xaxis, XAxis, double, 3);
  vtkMRMLReadXMLVectorMacro(yaxis, YAxis, double, 3);
  vtkMRMLReadXMLVectorMacro(zaxis, ZAxis, double, 3);
  vtkMRMLReadXMLIntMacro(method, Method);
  vtkMRMLReadXMLIntMacro(axisMode, AxisMode);
  vtkMRMLReadXMLIntMacro(reformat, Reformat);
  vtkMRMLReadXMLIntMacro(computeCenter, ComputeCenter);
  vtkMRMLReadXMLIntMacro(refineCenter, RefineCenter);
  vtkMRMLReadXMLFloatMacro(airBaselineIntensity, AirBaselineIntensity);
  vtkMRMLReadXMLFloatMacro(segmentPercentage, SegmentPercentage);
  vtkMRMLReadXMLFloatMacro(resolution, Resolution);
  vtkMRMLReadXMLIntMacro(reconstruction, Reconstruction);
  vtkMRMLReadXMLStringMacro(airwayImagePrefix, AirwayImagePrefix);
  vtkMRMLReadXMLIntMacro(saveAirwayImage, SaveAirwayImage);
  // Scenes of old versions have the ID of the volume in an attribute
  vtkMRMLReadXMLStringMacro(volumeNodeID, VolumeNodeID);
  vtkMRMLReadXMLEndMacro();
}

//----------------------------------------------------------------------------
void vtkMRMLAirwayNode::CopyContent(vtkMRMLNode *anode, bool deepCopy/*=true*/)
{
  MRMLNodeModifyBlocker blocker(this);

  Superclass::CopyContent(anode, deepCopy);

  vtkMRMLCopyBeginMacro(anode);
  vtkMRMLCopyFloatMacro(Threshold);
  vtkMRMLCopyVectorMacro(XYZ, double, 3);
  vtkMRMLCopyVectorMacro(CenterXYZ, double, 3);
  vtkMRMLCopyVectorMacro(XAxis, double, 3);
  vtkMRMLCopyVectorMacro(YAxis, double, 3);
  vtkMRMLCopyVectorMacro(ZAxis, double, 3);
  vtkMRMLCopyIntMacro(Method);
  vtkMRMLCopyIntMacro(AxisMode);
  vtkMRMLCopyIntMacro(Reformat);
  vtkMRMLCopyIntMacro(ComputeCenter);
  vtkMRMLCopyIntMacro(RefineCenter);
  vtkMRMLCopyFloatMacro(AirBaselineIntensity);
  vtkMRMLCopyFloatMacro(SegmentPercentage);
  vtkMRMLCopyFloatMacro(Resolution);
  vtkMRMLCopyIntMacro(Reconstruction);
  vtkMRMLCopyStringMacro(AirwayImagePrefix);
  vtkMRMLCopyIntMacro(SaveAirwayImage);
  vtkMRMLCopyEndMacro();
}

//----------------------------------------------------------------------------
void vtkMRMLAirwayNode::PrintSelf(ostream& os, vtkIndent indent)
{
  Superclass::PrintSelf(os,indent);

  vtkMRMLPrintBeginMacro(os, indent);
  vtkMRMLPrintStringMacro(VolumeNodeID);
  vtkMRMLPrintFloatMacro(Threshold);
  vtkMRMLPrintVectorMacro(XYZ, double, 3);
  vtkMRMLPrintVectorMacro(CenterXYZ, double, 3);
  vtkMRMLPrintVectorMacro(XAxis, double, 3);
  vtkMRMLPrintVectorMacro(YAxis, double, 3);
  vtkMRMLPrintVectorMacro(ZAxis, double, 3);
  vtkMRMLPrintIntMacro(Method);
  vtkMRMLPrintIntMacro(AxisMode);
  vtkMRMLPrintIntMacro(Reformat);
  vtkMRMLPrintIntMacro(ComputeCenter);
  vtkMRMLPrintIntMacro(RefineCenter);
  vtkMRMLPrintFloatMacro(AirBaselineIntensity);
  vtkMRMLPrintFloatMacro(SegmentPercentage);
  vtkMRMLPrintFloatMacro(Resolution);
  vtkMRMLPrintIntMacro(Reconstruction);
  vtkMRMLPrintStringMacro(AirwayImagePrefix);
  vtkMRMLPrintIntMacro(SaveAirwayImage);
  vtkMRMLPrintEndMacro();
}

//----------------------------------------------------------------------------
void vtkMRMLAirwayNode::SetVolumeNodeID(const char* volumeNodeID)
{
  this->SetNodeReferenceID(this->GetVolumeNodeReferenceRole(), volumeNodeID);
}

//----------------------------------------------------------------------------
const char* vtkMRMLAirwayNode::GetVolumeNodeID()
{
  return this->GetNodeReferenceID(this->GetVolumeNodeReferenceRole());
}

//----------------------------------------------------------------------------
void vtkMRMLAirwayNode::RemoveResults(int methodName)
{
  this->Mean.erase(methodName);
  this->Std.erase(methodName);
  this->Min.erase(methodName);
  this->Max.erase(methodName);
  this->EllipseInside.erase(methodName);
  this->EllipseOutside.erase(methodName);
}

//----------------------------------------------------------------------------
void vtkMRMLAirwayNode::RemoveAllResults()
{
  this->Mean.clear();
  this->Std.clear();
  this->Min.clear();
  this->Max.clear();
  this->EllipseInside.clear();
  this->EllipseOutside.clear();
  this->Ellipse->Initialize();
}

void vtkMRMLAirwayNode::SetEllipseInside(int methodName, vtkEllipseFitting* value)
{
  SetResult<vtkEllipseFitting>(this->EllipseInside, methodName, value);
}

void vtkMRMLAirwayNode::SetEllipseOutside(int methodName, vtkEllipseFitting* value)
{
  SetResult<vtkEllipseFitting>(this->EllipseOutside, methodName, value);
}

vtkEllipseFitting*
vtkMRMLAirwayNode::GetEllipseInside(int methodName)
{
  return GetResult<vtkEllipseFitting>(this->EllipseInside, methodName);
}

vtkEllipseFitting*
vtkMRMLAirwayNode::GetEllipseOutside(int methodName)
{
  return GetResult<vtkEllipseFitting>(this->EllipseOutside, methodName);
}

vtkDoubleArray*
vtkMRMLAirwayNode::GetMean(int methodName)
{
  return GetResult<vtkDoubleArray>(this->Mean, methodName);
}
vtkDoubleArray*
vtkMRMLAirwayNode::GetStd(int methodName)
{
  return GetResult<vtkDoubleArray>(this->Std, methodName);
}
vtkDoubleArray*
vtkMRMLAirwayNode::GetMin(int methodName)
{
  return GetResult<vtkDoubleArray>(this->Min, methodName);
}
vtkDoubleArray*
vtkMRMLAirwayNode::GetMax(int methodName)
{
  return GetResult<vtkDoubleArray>(this->Max, methodName);
}

void vtkMRMLAirwayNode::SetMean(int methodName, vtkDoubleArray* values)
{
  SetResult<vtkDoubleArray>(this->Mean, methodName, values);
}

void vtkMRMLAirwayNode::SetStd(int methodName, vtkDoubleArray* values)
{
  SetResult<vtkDoubleArray>(this->Std, methodName, values);
}

void vtkMRMLAirwayNode::SetMin(int methodName, vtkDoubleArray* values)
{
  SetResult<vtkDoubleArray>(this->Min, methodName, values);
}
void vtkMRMLAirwayNode::SetMax(int methodName, vtkDoubleArray* values)
{
  SetResult<vtkDoubleArray>(this->Max, methodName, values);
}
