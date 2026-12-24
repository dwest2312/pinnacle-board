#include <math.h>
#include <string.h>
#include <stdlib.h>
#define K 12
/* rows sorted by game, home rows then away rows. gs/ge index rows per game/side. Outputs pregame features only. */
int feats(int ng,int np,const int*gs,const int*ge,const int*qs,const int*qe,const int*season,const int*day,const int*pl,const double*min,const unsigned char*av,const double*pr,const double*st,const double*par,const double*repl,double*F,double*mis){
 /* par: 0 stat half-life games(decay per game) 1 prior minutes 2 minutes ema alpha 3 season decay 4 new-player minutes 5 pm prior minutes 6 pm decay */
 double*S=calloc(np*K,8),*W=calloc(np,8),*WP=calloc(np,8),*M=malloc(np*8);int*ls=malloc(np*4),*ld=malloc(np*4);
 for(int i=0;i<np;i++){M[i]=-1;ls[i]=-1;ld[i]=0;}
 double em[64];
 for(int g=0;g<ng;g++)for(int s=0;s<2;s++){
  int a=qs[2*g+s],b=qe[2*g+s],n=b-a;if(n>64)n=64;double tot=0;
  for(int i=0;i<n;i++){int p=pl[a+i];
   if(ls[p]!=season[g]){if(ls[p]>=0){for(int k=0;k<K;k++)S[p*K+k]*=par[3];W[p]*=par[3];WP[p]*=par[3];}ls[p]=season[g];}
   em[i]=pr[a+i]*(M[p]<0?par[4]:M[p]);tot+=em[i];}
  /* spread missing minutes: scale to 240, cap at 39 */
  for(int it=0;it<6;it++){double t=0,fr=0;for(int i=0;i<n;i++){t+=em[i];if(em[i]<39)fr+=em[i];}if(fr<=0)break;double need=240-t;if(fabs(need)<.1)break;double f=1+need/fr;if(f<.3)f=.3;if(f>1.8)f=1.8;for(int i=0;i<n;i++)if(em[i]<39){em[i]*=f;if(em[i]>39)em[i]=39;}}
  mis[2*g+s]=tot;double*o=F+(2*g+s)*K;for(int k=0;k<K;k++)o[k]=0;
  for(int i=0;i<n;i++){int p=pl[a+i];double w=em[i]/240.;
   for(int k=0;k<K;k++){double pr=k==K-1?par[5]:par[1],ww=k==K-1?WP[p]:W[p];o[k]+=w*(S[p*K+k]+pr*repl[k])/(ww+pr);}}
 if(s==1)for(int q=0;q<2;q++)for(int r=gs[2*g+q];r<ge[2*g+q];r++){int p=pl[r];double m=min[r];
   if(!av[r])continue;
   if(m>0){for(int k=0;k<K;k++){double d=k==K-1?par[6]:par[0];S[p*K+k]=S[p*K+k]*d+st[r*K+k];}W[p]=W[p]*par[0]+m;WP[p]=WP[p]*par[6]+m;}
   M[p]=M[p]<0?m:M[p]+par[2]*(m-M[p]);ld[p]=day[g];}
 }
 free(S);free(W);free(WP);free(M);free(ls);free(ld);return 0;}
