#include <math.h>
#include <string.h>
#define N 66
/* par: 0 v0 1 carry 2 q(per week) 3 qmu 4 Rm 5 Rt 6 ratio(def/off) 7 vmu 8 qha; offM/offT = known effects for the game; ym/yt = learned signal */
int kf(int n,int T,const int*s,const int*day,const int*a,const int*h,const double*neu,const double*offM,const double*offT,const double*ym,const double*yt,const double*par,double mu0,double*pm,double*pt){
 static double x[N],P[N][N],K[N],Ph[N];int D=2*T+2,M=2*T,A=M+1,cs=-1,cd=0;
 for(int i=0;i<n;i++){
  if(s[i]!=cs){
   if(cs<0){memset(P,0,sizeof P);memset(x,0,sizeof x);x[M]=mu0;x[A]=2.3;P[A][A]=.5;}
   for(int j=0;j<2*T;j++)x[j]*=par[1];
   for(int o=0;o<2;o++){double m=0;for(int j=0;j<T;j++)m+=x[o*T+j]/T;for(int j=0;j<T;j++)x[o*T+j]-=m;}
   for(int j=0;j<D;j++)for(int k=0;k<D;k++)if(j<2*T||k<2*T)P[j][k]=0;
   for(int j=0;j<T;j++){P[j][j]=par[0];P[T+j][T+j]=par[0]*par[6];}
   P[M][M]+=par[7];P[A][A]+=.05;cs=s[i];cd=day[i];}
  double dd=(day[i]-cd)/7.;if(dd>0){if(dd>2)dd=2;for(int j=0;j<T;j++){P[j][j]+=par[2]*dd;P[T+j][T+j]+=par[2]*par[6]*dd;}P[M][M]+=par[3]*dd;P[A][A]+=par[8]*dd;cd=day[i];}
  int im[5]={h[i],a[i],T+a[i],T+h[i],A};double cm[5]={1,-1,1,-1,1-neu[i]};int it[5]={h[i],a[i],T+a[i],T+h[i],M};double ct[5]={1,1,1,1,2};
  double m=offM[i],t=offT[i];for(int j=0;j<5;j++){m+=cm[j]*x[im[j]];t+=ct[j]*x[it[j]];}pm[i]=m;pt[i]=t;
  if(isnan(ym[i]))continue;
  for(int o=0;o<2;o++){int*id=o?it:im;double*c=o?ct:cm;double S=par[4+o],e=o?yt[i]-offT[i]:ym[i]-offM[i];
   for(int j=0;j<5;j++)e-=c[j]*x[id[j]];
   for(int r=0;r<D;r++){double v=0;for(int j=0;j<5;j++)v+=P[r][id[j]]*c[j];Ph[r]=v;}
   for(int j=0;j<5;j++)S+=c[j]*Ph[id[j]];
   for(int r=0;r<D;r++){K[r]=Ph[r]/S;x[r]+=K[r]*e;for(int k=0;k<D;k++)P[r][k]-=K[r]*Ph[k];}}
 }
 return 0;}
