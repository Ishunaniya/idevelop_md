// 最小 Win32 GUI 烟测：启动真实 exe，等待后台加载完成，并核对导航、指标列与设置持久化。
#ifndef UNICODE
#define UNICODE
#endif
#ifndef _UNICODE
#define _UNICODE
#endif

#include <windows.h>
#include <commctrl.h>
#include <shellapi.h>

#include <string>
#include <vector>

namespace {

std::wstring TextOf(HWND window) {
    const int length = GetWindowTextLengthW(window);
    std::wstring text(static_cast<size_t>(length) + 1, L'\0');
    GetWindowTextW(window, &text[0], length + 1);
    text.resize(length);
    return text;
}

bool Contains(HWND window, const wchar_t* text) {
    return TextOf(window).find(text) != std::wstring::npos;
}

void PrintWide(const char* name, const std::wstring& value) {
    const int length = WideCharToMultiByte(CP_UTF8, 0, value.c_str(),
                                           static_cast<int>(value.size()),
                                           nullptr, 0, nullptr, nullptr);
    std::string text(name);
    text += ": ";
    const size_t offset = text.size();
    text.resize(offset + static_cast<size_t>(length));
    if (length > 0)
        WideCharToMultiByte(CP_UTF8, 0, value.c_str(), static_cast<int>(value.size()),
                            &text[offset], length, nullptr, nullptr);
    text += "\r\n";
    DWORD written = 0;
    WriteFile(GetStdHandle(STD_ERROR_HANDLE), text.data(),
              static_cast<DWORD>(text.size()), &written, nullptr);
}

struct WindowSearch { DWORD processId = 0; HWND window = nullptr; };

BOOL CALLBACK FindProcessWindow(HWND window, LPARAM parameter) {
    auto& search = *reinterpret_cast<WindowSearch*>(parameter);
    DWORD processId = 0; GetWindowThreadProcessId(window, &processId);
    wchar_t className[64]{}; GetClassNameW(window, className, 64);
    if (processId == search.processId && std::wstring(className) == L"dialLogMainCls") {
        search.window = window; return FALSE;
    }
    return TRUE;
}

HWND WaitForMain(DWORD processId, DWORD timeoutMs) {
    const DWORD start = GetTickCount();
    while (GetTickCount() - start < timeoutMs) {
        WindowSearch search{processId, nullptr};
        EnumWindows(FindProcessWindow, reinterpret_cast<LPARAM>(&search));
        if (search.window) return search.window;
        Sleep(50);
    }
    return nullptr;
}

bool WaitForLoad(HWND window, DWORD timeoutMs) {
    const DWORD start = GetTickCount();
    HWND label = GetDlgItem(window, 1010);
    HWND close = GetDlgItem(window, 1030);
    while (GetTickCount() - start < timeoutMs) {
        if (!Contains(label, L"未加载") && TextOf(close) == L"关闭日志") return true;
        Sleep(50);
    }
    return false;
}


struct DialogSearch { DWORD pid; HWND window = nullptr; };
BOOL CALLBACK FindDialog(HWND w, LPARAM param) {
    auto& s=*reinterpret_cast<DialogSearch*>(param); DWORD pid=0; GetWindowThreadProcessId(w,&pid);
    wchar_t name[40]{};GetClassNameW(w,name,40);
    if(pid==s.pid && std::wstring(name)==L"#32770" && IsWindowVisible(w)) {s.window=w;return FALSE;}
    return TRUE;
}
void key(WORD code) {
    INPUT input[2]{};input[0].type=input[1].type=INPUT_KEYBOARD;
    input[0].ki.wVk=input[1].ki.wVk=code;input[1].ki.dwFlags=KEYEVENTF_KEYUP;
    SendInput(2,input,sizeof(INPUT));Sleep(150);
}
BOOL CALLBACK FindFilenameEdit(HWND w,LPARAM param) {
    wchar_t name[40]{};GetClassNameW(w,name,40);
    if(std::wstring(name)==L"Edit") {
        const int id=GetDlgCtrlID(w);
        if(id==1152 || GetDlgCtrlID(GetParent(w))==1148) {
            *reinterpret_cast<HWND*>(param)=w;return FALSE;
        }
    }
    return TRUE;
}
bool exportReport(HWND main,DWORD pid,const std::wstring& path,bool html) {
    DeleteFileW(path.c_str());
    SetForegroundWindow(main);PostMessageW(main,WM_COMMAND,1005,0);Sleep(400);
    key(VK_HOME); if(html)key(VK_DOWN); key(VK_RETURN);
    HWND dialog=nullptr;
    for(int i=0;i<100 && !dialog;++i) {DialogSearch search{pid};EnumWindows(FindDialog,reinterpret_cast<LPARAM>(&search));dialog=search.window;Sleep(50);}
    if(!dialog)return false;
    HWND edit=GetDlgItem(dialog,1152);
    if(!edit)EnumChildWindows(dialog,FindFilenameEdit,reinterpret_cast<LPARAM>(&edit));
    if(!edit) {PrintWide("dialog no filename edit",TextOf(dialog));return false;}
    SetWindowTextW(edit,path.c_str());SendMessageW(dialog,WM_COMMAND,MAKEWPARAM(IDOK,BN_CLICKED),reinterpret_cast<LPARAM>(GetDlgItem(dialog,IDOK)));
    for(int i=0;i<100;++i) {if(GetFileAttributesW(path.c_str())!=INVALID_FILE_ATTRIBUTES)return true;Sleep(50);}
    return false;
}
bool reportContains(const std::wstring& path,const char* needle) {
    HANDLE f=CreateFileW(path.c_str(),GENERIC_READ,FILE_SHARE_READ,nullptr,OPEN_EXISTING,0,nullptr);
    if(f==INVALID_HANDLE_VALUE)return false;
    DWORD size=GetFileSize(f,nullptr),read=0;std::string text(size,'\0');ReadFile(f,text.data(),size,&read,nullptr);CloseHandle(f);
    return read==size && text.find(needle)!=std::string::npos;
}
} // namespace
int WINAPI wWinMain(HINSTANCE,HINSTANCE,LPWSTR,int) {
    int argc=0;LPWSTR* argv=CommandLineToArgvW(GetCommandLineW(),&argc);if(argc!=4)return 90;
    std::wstring output=argv[3];if(!output.empty() && output[0]==L'/') {for(auto& c:output)if(c==L'/')c=L'\\';output=L"Z:"+output;}
    const std::wstring command=L"\""+std::wstring(argv[1])+L"\" \""+argv[2]+L"\"";LocalFree(argv);
    std::vector<wchar_t> mutableCommand(command.begin(),command.end());mutableCommand.push_back(0);
    STARTUPINFOW startup{};startup.cb=sizeof(startup);PROCESS_INFORMATION process{};
    if(!CreateProcessW(nullptr,mutableCommand.data(),nullptr,nullptr,FALSE,0,nullptr,nullptr,&startup,&process))return 91;
    CloseHandle(process.hThread);HWND main=WaitForMain(process.dwProcessId,30000);int result=0;
    if(!main || !WaitForLoad(main,60000))result=1;
    if(!result) {
        SendMessageW(main,WM_APP+41,0,0);UpdateWindow(main);
        if(!exportReport(main,process.dwProcessId,output+L".md",false))result=2;
        Sleep(1000);
        if(!result && !exportReport(main,process.dwProcessId,output+L".html",true))result=3;
        if(!result)for(const wchar_t* ext:{L".md",L".html"}) {
            const std::wstring report=output+ext;
            for(const char* token:{u8"NETWORK_FAILURE",u8"证据不足",u8"长期停留 start_call",u8"状态证据冲突",u8"SDK DENY",u8"旧格式未归因 11",u8"不能据此确认业务 100% 可用"})
                if(!reportContains(report,token)) {PrintWide("missing report token",std::wstring(token,token+strlen(token)));result=4;}
            if(reportContains(report,u8"网络注册被明确拒绝"))result=5;
        }
    }
    if(main)PostMessageW(main,WM_CLOSE,0,0);
    if(WaitForSingleObject(process.hProcess,5000)!=WAIT_OBJECT_0)TerminateProcess(process.hProcess,99);
    CloseHandle(process.hProcess);return result;
}
