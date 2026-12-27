#include <stdio.h>
#include <limits.h>
#include <unistd.h>
#include <stdlib.h>
#include <string.h>
int main(int argc,char **argv){
    char root[PATH_MAX],exe[PATH_MAX],script[PATH_MAX];
    ssize_t n=readlink("/proc/self/exe",root,sizeof(root)-1);
    if(n<=0 || n>=sizeof(root)-80)return 1;
    root[n]=0;
    char *slash=strrchr(root,'/');if(!slash)return 1;*slash=0;
    snprintf(exe,sizeof(exe),"%s/app/runtime/bin/python3.14",root);
    snprintf(script,sizeof(script),"%s/app/desktop.py",root);
    char **a=calloc(argc+8,sizeof(char*));if(!a)return 1;
    a[0]=exe;a[1]="-I";a[2]="-S";a[3]="-B";a[4]="-X";a[5]="utf8";a[6]=script;
    for(int i=1;i<argc;i++)a[i+6]=argv[i];
    execv(exe,a);perror("Cannot start bundled runtime");return 1;
}
