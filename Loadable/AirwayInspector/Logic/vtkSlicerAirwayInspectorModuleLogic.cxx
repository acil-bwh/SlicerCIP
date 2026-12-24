// Annotation includes
#include "vtkSlicerAirwayInspectorModuleLogic.h"

// MRML includes
#include <vtkMRMLScene.h>
#include <vtkMRMLAirwayNode.h>
#include <vtkMRMLSliceNode.h>
#include <vtkMRMLScalarVolumeNode.h>

// VTK includes
#include <vtkImageData.h>
#include <vtkNew.h>
#include <vtkObjectFactory.h>
#include <vtkImageEllipsoidSource.h>
#include <vtkImageCast.h>
#include <vtkImageMapToColors.h>
#include <vtkLookupTable.h>
#include <vtkEllipseFitting.h>
#include <vtkMatrix4x4.h>
#include <vtkImageThreshold.h>
#include <vtkImageReslice.h>
#include <vtkImageSeedConnectivity.h>
#include <vtkComputeCentroid.h>

#include <vtkImageResliceWithPlane.h>
#include <vtkComputeAirwayWall.h>

// STD includes
#include <cmath>
#include <string>
#include <sstream>

//-----------------------------------------------------------------------------
namespace
{
/// Volume of the airway, NULL if it is not in the scene or if it has no voxels
vtkMRMLScalarVolumeNode* GetInputVolume(vtkMRMLScene* scene, vtkMRMLAirwayNode* node)
{
  if (!scene || !node)
    {
    return 0;
    }
  vtkMRMLScalarVolumeNode *volumeNode = vtkMRMLScalarVolumeNode::SafeDownCast(
    scene->GetNodeByID(node->GetVolumeNodeID()));
  if (!volumeNode || !volumeNode->GetImageData() || !volumeNode->GetImageData()->GetScalarPointer())
    {
    return 0;
    }
  return volumeNode;
}

std::string GetResultName(int method, const char* statistic)
{
  std::stringstream name;
  name << "airwaymetrics-" << method << "-" << statistic;
  return name.str();
}
}

//-----------------------------------------------------------------------------
vtkStandardNewMacro(vtkSlicerAirwayInspectorModuleLogic)

//-----------------------------------------------------------------------------
// vtkSlicerAirwayInspectorModuleLogic methods
//-----------------------------------------------------------------------------
vtkSlicerAirwayInspectorModuleLogic::vtkSlicerAirwayInspectorModuleLogic()
{
  this->SelfTuneModelSmooth[0]=0.0017;
  this->SelfTuneModelSmooth[1]=454.0426;
  this->SelfTuneModelSmooth[2]=3.0291;
  this->SelfTuneModelSharp[0]=0.0020;
  this->SelfTuneModelSharp[1]=493.6570;
  this->SelfTuneModelSharp[2]=2.9639;

  this->Reslicer = vtkImageResliceWithPlane::New();
  this->WallSolver = vtkComputeAirwayWall::New();
  this->WallSolver->SetMethod(1);
}

//-----------------------------------------------------------------------------
vtkSlicerAirwayInspectorModuleLogic::~vtkSlicerAirwayInspectorModuleLogic()
{
  this->Reslicer->Delete();
  this->WallSolver->Delete();
}

//-----------------------------------------------------------------------------
void vtkSlicerAirwayInspectorModuleLogic::PrintSelf(ostream& os, vtkIndent indent)
{
  Superclass::PrintSelf(os, indent);
}

//-----------------------------------------------------------------------------
void vtkSlicerAirwayInspectorModuleLogic::RegisterNodes()
{
  if (!this->GetMRMLScene())
    {
    return;
    }
  this->GetMRMLScene()->RegisterNodeClass(vtkNew<vtkMRMLAirwayNode>());
}

//-----------------------------------------------------------------------------
vtkMRMLAirwayNode* vtkSlicerAirwayInspectorModuleLogic::AddAirwayNode(const char *volumeNodeID,
                                                                      double x, double y, double z)
{
  vtkMRMLAirwayNode *airwayNode = 0;
  if (volumeNodeID && this->GetMRMLScene())
  {
    airwayNode = vtkMRMLAirwayNode::New();

    airwayNode->SetVolumeNodeID(volumeNodeID);
    airwayNode->SetXYZ(x, y, z);
    airwayNode->SetCenterXYZ(x, y, z);
    this->GetMRMLScene()->AddNode(airwayNode);

    airwayNode->Delete();
  }
  return airwayNode;
}

////////////////////////////
vtkImageData* vtkSlicerAirwayInspectorModuleLogic::CreateAirwaySlice(vtkMRMLAirwayNode *node)
{
  vtkMRMLScalarVolumeNode *volumeNode = GetInputVolume(this->GetMRMLScene(), node);
  if (volumeNode == 0)
    {
    return 0;
    }

  vtkImageData *inputImage = volumeNode->GetImageData();

  node->SetCenterXYZ(node->GetXYZ());
  if (node->GetComputeCenter())
    {
    this->ComputeCenter(node);
    }

  double p[3],ijk[3];

  // KNOWN ISSUE (see Docs/KnownIssues.md): the image of a volume node has spacing 1, so the
  // resolution of the slice and all the lengths measured on it are in voxels, not in mm.
  double resolution = node->GetResolution();
  this->Reslicer->SetInPlane(!node->GetReformat());
  this->Reslicer->SetInputData(inputImage);
  this->Reslicer->SetInterpolationModeToCubic();
  this->Reslicer->SetComputeCenter(node->GetRefineCenter());
  this->Reslicer->SetDimensions(256,256,1);
  this->Reslicer->SetSpacing(resolution,resolution,resolution);
  this->Reslicer->ComputeAxesOn();

  // In RAS
  node->GetCenterXYZ(p);

  vtkNew<vtkMatrix4x4> rasToIJK;
  volumeNode->GetRASToIJKMatrix(rasToIJK);
  double xyz[4];
  xyz[0] = p[0];
  xyz[1] = p[1];
  xyz[2] = p[2];
  xyz[3] = 1;
  double *tmp = rasToIJK->MultiplyDoublePoint(xyz);

  ijk[0] = tmp[0];
  ijk[1] = tmp[1];
  ijk[2] = tmp[2];

  this->Reslicer->SetCenter(ijk[0],ijk[1],ijk[2]);

  this->Reslicer->Update();

  node->SetXAxis(this->Reslicer->GetXAxis());
  node->SetYAxis(this->Reslicer->GetYAxis());
  node->SetZAxis(this->Reslicer->GetZAxis());

  vtkImageData *image = vtkImageData::New();
  image->DeepCopy(this->Reslicer->GetOutput());
  node->SetAirwayImage(image);
  image->Delete();

  return image;
}

////////////////////////////
void vtkSlicerAirwayInspectorModuleLogic::ComputeAirwayWall(vtkImageData* sliceImage, vtkMRMLAirwayNode *node, int method)
{
  vtkMRMLScalarVolumeNode *volumeNode = GetInputVolume(this->GetMRMLScene(), node);
  if (volumeNode == 0 || sliceImage == 0)
    {
    return;
    }

  this->WallSolver->SetMethod(method);
  this->WallSolver->SetDelta(0.5);
  this->WallSolver->SetWallThreshold(node->GetThreshold());

  if (!node->GetEllipseInside(method))
    {
    node->SetEllipseInside(method, vtkNew<vtkEllipseFitting>());
    }
  vtkEllipseFitting* ellipseInside = node->GetEllipseInside(method);

  if (!node->GetEllipseOutside(method))
    {
    node->SetEllipseOutside(method, vtkNew<vtkEllipseFitting>());
    }
  vtkEllipseFitting* ellipseOutside = node->GetEllipseOutside(method);

  if (!node->GetMean(method))
    {
    node->SetMean(method, vtkNew<vtkDoubleArray>());
    }
  vtkDoubleArray *mean = node->GetMean(method);

  if (!node->GetStd(method))
    {
    node->SetStd(method, vtkNew<vtkDoubleArray>());
    }
  vtkDoubleArray *std = node->GetStd(method);

  if (!node->GetMin(method))
    {
    node->SetMin(method, vtkNew<vtkDoubleArray>());
    }
  vtkDoubleArray *min = node->GetMin(method);

  if (!node->GetMax(method))
    {
    node->SetMax(method, vtkNew<vtkDoubleArray>());
    }
  vtkDoubleArray *max = node->GetMax(method);

  mean->SetName(GetResultName(method, "mean").c_str());
  std->SetName(GetResultName(method, "std").c_str());
  min->SetName(GetResultName(method, "min").c_str());
  max->SetName(GetResultName(method, "max").c_str());
  node->GetEllipse()->SetName(GetResultName(method, "ellips").c_str());

  int nc = this->WallSolver->GetNumberOfQuantities();
  int np = 1;

  mean->SetNumberOfComponents(nc);
  mean->SetNumberOfTuples(np);
  std->SetNumberOfComponents(nc);
  std->SetNumberOfTuples(np);
  min->SetNumberOfComponents(nc);
  min->SetNumberOfTuples(np);
  max->SetNumberOfComponents(nc);
  max->SetNumberOfTuples(np);
  node->GetEllipse()->SetNumberOfComponents(6);
  node->GetEllipse()->SetNumberOfTuples(np);

  this->WallSolver->SetInputData(sliceImage);

   //Maybe we have to update the threshold depending on the center value.
   if (this->WallSolver->GetMethod()==2)
   {
     // Use self tune phase congruency
     vtkComputeAirwayWall *tmp = vtkComputeAirwayWall::New();
     this->SetWallSolver(this->WallSolver,tmp);
     // KNOWN ISSUE (see Docs/KnownIssues.md): this is the last airway that was resliced, which
     // is not the airway of the node if several airways are analyzed one after the other.
     tmp->SetInputData(this->Reslicer->GetOutput());
     tmp->ActivateSectorOff();
     tmp->SetBandwidth(1.577154);
     tmp->SetNumberOfScales(12);
     tmp->SetMultiplicativeFactor(1.27);
     tmp->SetMinimumWavelength(2);
     tmp->UseWeightsOn();
     vtkDoubleArray *weights = vtkDoubleArray::New();
     weights->SetNumberOfTuples(12);
     double tt[12]={1.249966,0.000000,0.000000,0.734692,0.291580,0.048616,0.718651,0.000000,0.620357,0.212188,0.000000,1.094157};
     for (int i=0;i<12;i++)
     {
       weights->SetValue(i,tt[i]);
     }
     tmp->SetWeights(weights);
     tmp->Update();
     double wt = tmp->GetStatsMean()->GetComponent(2,0);
     tmp->Delete();
     weights->Delete();
     double ml;
     double *factors = this->SelfTuneModelSmooth;
     if (node->GetReconstruction() == vtkMRMLAirwayNode::SHARP)
     {
       factors = this->SelfTuneModelSharp;
     }
     ml = exp(factors[0]*pow(log(wt*factors[1]),factors[2]));
     this->WallSolver->SetMultiplicativeFactor(ml);
   }

   this->WallSolver->Update();

   if (this->WallSolver->GetInnerContour()->GetNumberOfPoints() >= 3)
   {
     ellipseInside->SetInputData(this->WallSolver->GetInnerContour());
     ellipseInside->Update();
   }
    if (this->WallSolver->GetOuterContour()->GetNumberOfPoints() >= 3)
    {
      ellipseOutside->SetInputData(this->WallSolver->GetOuterContour());
      ellipseOutside->Update();
    }

   // Collect results and assign them to the node
   for (int c = 0; c < this->WallSolver->GetNumberOfQuantities();c++)
   {
     mean->SetComponent(0,c,this->WallSolver->GetStatsMean()->GetComponent(c,0));
     std->SetComponent(0,c,this->WallSolver->GetStatsStd()->GetComponent(c,0));
     min->SetComponent(0,c,this->WallSolver->GetStatsMin()->GetComponent(c,0));
     max->SetComponent(0,c,this->WallSolver->GetStatsMax()->GetComponent(c,0));
   }

   double resolution = node->GetResolution();

   node->GetEllipse()->SetComponent(0,0,ellipseInside->GetMinorAxisLength()*resolution);
   node->GetEllipse()->SetComponent(0,1,ellipseInside->GetMajorAxisLength()*resolution);
   node->GetEllipse()->SetComponent(0,2,ellipseInside->GetAngle());
   node->GetEllipse()->SetComponent(0,3,ellipseOutside->GetMinorAxisLength()*resolution);
   node->GetEllipse()->SetComponent(0,4,ellipseOutside->GetMajorAxisLength()*resolution);
   node->GetEllipse()->SetComponent(0,5,ellipseOutside->GetAngle());

  return;
}

void vtkSlicerAirwayInspectorModuleLogic::CreateColorImage(vtkImageData *resliceCT,
                                                           vtkImageData *colorImage)
{
  vtkImageMapToColors *rgbFilter = vtkImageMapToColors::New();
  vtkLookupTable *lut = vtkLookupTable::New();

  rgbFilter->SetInputData(resliceCT);
  rgbFilter->SetOutputFormatToRGB();

  lut->SetSaturationRange(0,0);
  lut->SetHueRange(0,0);
  lut->SetValueRange(0,1);
  lut->SetTableRange(-1000, -500);
  lut->Build();
  rgbFilter->SetLookupTable(lut);

  rgbFilter->Update();

  vtkImageData *rgbImage=rgbFilter->GetOutput();

  colorImage->DeepCopy(rgbImage);

  lut->Delete();
  rgbFilter->Delete();
}

void vtkSlicerAirwayInspectorModuleLogic::AddEllipsesToImage(vtkImageData *sliceRGBImage,
                                                             vtkMRMLAirwayNode *node,
                                                             vtkImageData *rgbImage)
{
  if (sliceRGBImage == NULL || rgbImage == NULL || node == NULL)
  {
    return;
  }

  rgbImage->DeepCopy(sliceRGBImage);

  //Set Image voxels based on ellipse information
  if (node->GetEllipseInside(node->GetMethod()) && node->GetEllipseOutside(node->GetMethod()))
    {
    double sp[3];
    rgbImage->GetSpacing(sp);
    int npoints=128;

    vtkEllipseFitting *arr[2];
    arr[0]=node->GetEllipseInside(node->GetMethod());
    arr[1]=node->GetEllipseOutside(node->GetMethod());
    vtkEllipseFitting *eFit;

    float centerX = (node->GetEllipseInside(node->GetMethod())->GetCenter()[0] + node->GetEllipseOutside(node->GetMethod())->GetCenter()[0])/2.0;
    float centerY = (node->GetEllipseInside(node->GetMethod())->GetCenter()[1] + node->GetEllipseOutside(node->GetMethod())->GetCenter()[1])/2.0;

    int *extent = rgbImage->GetExtent();
    int colorChannel[2];
    colorChannel[0]=0;
    colorChannel[1]=1;
    for (int ii=0;ii<2;ii++)
      {
      //eFit = static_cast <vtkEllipseFitting > (arr->GetNextItemAsObject());
      eFit =arr[ii];
      for (int k=0;k<npoints;k++) {
        float t = -3.14159 + 2.0 * 3.14159 * k/(npoints -1.0);
        float angle = eFit->GetAngle();
        float px = centerX + eFit->GetMajorAxisLength() *cos(t) * cos(angle) -
                             eFit->GetMinorAxisLength() * sin(t) * sin(angle);
        float py = centerY + eFit->GetMajorAxisLength() *cos(t) * sin(angle) +
                             eFit->GetMinorAxisLength() * sin(t) * cos(angle);

        // Skip the points of the ellipse that are not in the image
        if (!(std::round(px) >= extent[0] && std::round(px) <= extent[1] &&
              std::round(py) >= extent[2] && std::round(py) <= extent[3]))
          {
          continue;
          }

        //Set Image Value with antialiasing
        //rx= floor(px);
        //ry= floor(py);
        //rgbImage->SetScalarComponentFromFloat(rx,ry,0,colorChannel[ii],255*(1-(rx-px))*(1-(ry-py)));
        //So on and so forth...
        // Simple NN
        for (int cc=0;cc<rgbImage->GetNumberOfScalarComponents();cc++)
          {
          rgbImage->SetScalarComponentFromFloat(std::round(px),std::round(py),0,cc,0);
          }

        rgbImage->SetScalarComponentFromFloat(std::round(px),std::round(py),0,colorChannel[ii],255);
        }
      }
    }
}

void vtkSlicerAirwayInspectorModuleLogic::SetWallSolver(vtkComputeAirwayWall *ref, vtkComputeAirwayWall *out)
{
  out->SetMethod(ref->GetMethod());
  out->SetWallThreshold(ref->GetWallThreshold());
  out->SetNumberOfScales(ref->GetNumberOfScales());
  out->SetBandwidth(ref->GetBandwidth());
  out->SetMinimumWavelength(ref->GetMinimumWavelength());
  out->SetMultiplicativeFactor(ref->GetMultiplicativeFactor());
  out->SetUseWeights(ref->GetUseWeights());
  out->SetWeights(ref->GetWeights());
  out->SetThetaMax(ref->GetThetaMax());
  out->SetThetaMin(ref->GetThetaMin());
  out->SetRMin(ref->GetRMin());
  out->SetRMax(ref->GetRMax());
  out->SetDelta(ref->GetDelta());
  out->SetScale(ref->GetScale());
  out->SetNumberOfThetaSamples(ref->GetNumberOfThetaSamples());
  out->SetAlpha(ref->GetAlpha());
  out->SetT(ref->GetT());
  out->SetActivateSector(ref->GetActivateSector());
}

/////////////////////////////////
void vtkSlicerAirwayInspectorModuleLogic::ComputeCenter(vtkMRMLAirwayNode* node)
{
  vtkMRMLScalarVolumeNode *volumeNode = GetInputVolume(this->GetMRMLScene(), node);
  if (volumeNode == 0)
    {
    return;
    }

  // Work on a copy that has the spacing of the volume and shares its voxels
  vtkNew<vtkImageData> inputImage;
  inputImage->ShallowCopy(volumeNode->GetImageData());
  double *p = node->GetXYZ();

  // convert RAS to IJK
  vtkNew<vtkMatrix4x4> rasToIJK;
  volumeNode->GetRASToIJKMatrix(rasToIJK);
  double xyz[4];
  xyz[0] = p[0];
  xyz[1] = p[1];
  xyz[2] = p[2];
  xyz[3] = 1;
  double *tmp = rasToIJK->MultiplyDoublePoint(xyz);
  double ijk[3];
  ijk[0] = tmp[0];
  ijk[1] = tmp[1];
  ijk[2] = tmp[2];

  double orig[3];
  int dim[3];
  dim[0] = 128;
  dim[1] = 128;
  dim[2] = 1;
  double outsp[3];
  outsp[0] = 0.25;
  outsp[1] = 0.25;
  outsp[2] = 0.25;

  double insp[3];

  inputImage->GetOrigin(orig);

  volumeNode->GetSpacing(insp);
  inputImage->SetSpacing(insp);

  double pixelshift = 0.5;
  double outcenter[3];
  for (int i=0; i<3; i++)
    {
    outcenter[i] = dim[i]*0.5 - pixelshift;
    }

  //Create helper objects
  // Set up options
  vtkImageReslice* rFind = vtkImageReslice::New();
  rFind->SetInputData(inputImage);
  rFind->SetOutputDimensionality( 2 );
  rFind->SetOutputExtent( 0, dim[0]-1,
                          0, dim[1]-1,
                          0, dim[2]-1);
  rFind->SetOutputSpacing(outsp);
  rFind->SetOutputOrigin(-1.0*outcenter[0]*outsp[0],
                         -1.0*outcenter[1]*outsp[1],
                         -1.0*outcenter[2]*outsp[2]);

  rFind->SetResliceAxesDirectionCosines( 1, 0, 0, 0, 1, 0, 0, 0, 1);
  rFind->SetResliceAxesOrigin(orig[0] + ijk[0]*insp[0],
                              orig[1] + ijk[1]*insp[1],
                              orig[2] + ijk[2]*insp[2]);
  rFind->SetInterpolationModeToLinear();
  rFind->Update();

  // Compute Threshold
  vtkImageThreshold *th = vtkImageThreshold::New();
  th->SetInputData(rFind->GetOutput());
  th->ThresholdBetween(node->GetAirBaselineIntensity(),
                       node->GetThreshold());
  th->SetInValue (1);
  th->SetOutValue (0);
  th->ReplaceInOn();
  th->ReplaceOutOn();
  th->SetOutputScalarTypeToUnsignedChar();
  th->Update();

  vtkImageSeedConnectivity *cc = vtkImageSeedConnectivity::New();
  cc->SetInputData(th->GetOutput());
  cc->AddSeed(outcenter[0]+0.5,outcenter[1]+0.5,outcenter[2]+0.5);
  cc->SetInputConnectValue(1);
  cc->SetOutputConnectedValue(1);
  cc->SetOutputUnconnectedValue(0);
  cc->Update();

  //Flag is zero if not CC has been found.
  int flag = cc->GetOutput()->GetScalarRange()[1];

  vtkComputeCentroid *ccen = vtkComputeCentroid::New();
  ccen->SetInputData(cc->GetOutput());
  ccen->Update();
  double *centroid = ccen->GetCentroid();

  // delta IJK
  // KNOWN ISSUE (see Docs/KnownIssues.md): the displacement of the centroid is in pixels of
  // 0.25 mm and it is added to an index of the volume.
  double wcp[4];
  for (int k=0; k<3; k++)
    {
    wcp[k] = ijk[k] + centroid[k] - outcenter[k];
    }
  wcp[3] = 1;

  // IJK to RAS
  rasToIJK->Invert();
  tmp = rasToIJK->MultiplyDoublePoint(wcp);
  wcp[0] = tmp[0];
  wcp[1] = tmp[1];
  wcp[2] = tmp[2];

  if (flag)
    {
    node->SetCenterXYZ(wcp);
    }

  rFind->Delete();
  th->Delete();
  cc->Delete();
  ccen->Delete();
}

