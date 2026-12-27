#define UNICODE
#define _UNICODE
#include <windows.h>
#include <wchar.h>
static WCHAR root[32768], executable[32768], script[32768],cmdline[32768];
static int fail(const WCHAR *what){
    MessageBoxW(NULL,what,L"FDMNES Studio",MB_ICONERROR|MB_OK|MB_SETFOREGROUND);return 1;
}
int WINAPI wWinMain(HINSTANCE a,HINSTANCE b,LPWSTR line,int show){
    DWORD len=GetModuleFileNameW(NULL,root,32768);
    if(!len||len>=16000)return fail(L"Please extract to a shorter path.");
    WCHAR *slash=wcsrchr(root,L'\\');
    if(!slash)return 1;
    *slash=0;
    swprintf(executable,32768,L"%ls\\app\\runtime\\pythonw.exe",root);
    swprintf(script,32768,L"%ls\\app\\desktop.py",root);
    if(GetFileAttributesW(script)==INVALID_FILE_ATTRIBUTES || GetFileAttributesW(executable)==INVALID_FILE_ATTRIBUTES)
        return fail(L"请先完整解压压缩包，保留 app 目录。请勿只复制启动文件。");
    swprintf(cmdline,32768,L"\"%ls\" -I -B -X utf8 \"%ls\"%ls",executable,script,wcscmp(line,L"--no-open")==0?L" --no-open":L"");
    STARTUPINFOW si={0};si.cb=sizeof si;
    PROCESS_INFORMATION proc;
    if(!CreateProcessW(executable,cmdline,NULL,NULL,FALSE,CREATE_NO_WINDOW,NULL,root,&si,&proc))
        return fail(L"无法启动内置环境。请将压缩包完整解压至本机文件夹，并确认使用 64 位 Windows。");
    CloseHandle(proc.hThread);
    WaitForSingleObject(proc.hProcess,INFINITE);
    DWORD code=1;
    GetExitCodeProcess(proc.hProcess,&code);
    CloseHandle(proc.hProcess);
    if(code!=0 && code!=42)return fail(L"未能正常启动，请检查压缩包是否完整。详情见用户目录 .fdmnes-studio 下的 startup.log。");
    return (int)code;
}
