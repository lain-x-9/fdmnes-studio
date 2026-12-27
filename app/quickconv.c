/* Single-edge XANES broadening. Variable linewidth from FDMNES manual p.63.
   Lorentzian over energy bins above E_cut, constant tail over 500 final grid
   intervals as measured against the 2026 engine. Gaussian FWHM integrates
   linearly interpolated spectrum; constant edge extension. */
#include <math.h>
#include <stddef.h>
#include <stdlib.h>
#if defined(_WIN32)
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif
#define PI 3.14159265358979323846
#define ROOT2 1.4142135623730950488
#define ROOT2PI 2.5066282746310005024
static inline double angle(double h,double a,double b,double w) {
    double den=h*h+a*b, num=h*w;
    if(den>0 && num<.1*den) {
        double r=num/den,t=r*r;
        return r*(1+t*(-1./3+t*(1./5+t*(-1./7+t*(1./9+t*(-1./11))))));
    }
    return atan2(num,den);
}
API int local_lorentz(int n,const double *x,const double *y,double gh,double gm,double ec,double el,double cut,double *z) {
    if(n<4||gh<=0||gm<0||ec<=0||el<=0||cut>=x[n-1])return 1;
    int start=0;while(start<n-1&&x[start]<cut)start++;
    double *buf=malloc((size_t)(n+1)*3*sizeof(double));if(!buf)return 2;
    double *l=buf,*r=buf+n+1,*w=buf+2*(n+1);
    double first=x[0]-.5*(x[1]-x[0]),step=x[n-1]-x[n-2],end=x[n-1]+.5*step;
    for(int j=start;j<n;j++) {
        l[j]=j==start?fmax(cut,first):.5*(x[j-1]+x[j]);
        r[j]=j==n-1?end:.5*(x[j]+x[j+1]);
        w[j]=r[j]-l[j];
    }
    for(int i=0;i<n;i++) {
        double e=(x[i]-cut)/ec,hh=gh*.5;
        if(e>0&&gm>0)hh+=.5*gm*(.5+atan(PI/3*gm/el*(e-1/(e*e)))/PI);
        double sum=0,E=x[i];
        for(int j=start;j<n;j++)if(w[j]>0)sum+=y[j]*angle(hh,l[j]-E,r[j]-E,w[j]);
        sum+=y[n-1]*angle(hh,end-E,end+500*step-E,500*step);
        z[i]=sum/PI;
    }
    free(buf);return 0;
}
static inline double mass(double a,double b) {
    if(a>=0)return .5*(erfc(a/ROOT2)-erfc(b/ROOT2));
    if(b<=0)return .5*(erfc(-b/ROOT2)-erfc(-a/ROOT2));
    return .5*(erf(b/ROOT2)-erf(a/ROOT2));
}
API int local_gauss(int n,const double *x,const double *y,double fwhm,double *z) {
    if(n<4||fwhm<0)return 1;
    if(fwhm==0){for(int i=0;i<n;i++)z[i]=y[i];return 0;}
    double s=fwhm/2.3548200450309493,radius=8*s;
    int lo=0,hi=0;
    for(int i=0;i<n;i++) {
        double E=x[i];
        while(lo<n-2&&x[lo+1]<E-radius)lo++;
        while(hi<n-1&&x[hi]<E+radius)hi++;
        double sum=.5*erfc((E-x[0])/(s*ROOT2))*y[0]+.5*erfc((x[n-1]-E)/(s*ROOT2))*y[n-1];
        for(int j=lo;j<hi;j++) {
            double a=(x[j]-E)/s,b=(x[j+1]-E)/s;
            double k=(y[j+1]-y[j])/(x[j+1]-x[j]);
            double m=mass(a,b),v=s/ROOT2PI*(exp(-.5*a*a)-exp(-.5*b*b));
            sum+=(y[j]+k*(E-x[j]))*m+k*v;
        }
        z[i]=sum;
    }
    return 0;
}
