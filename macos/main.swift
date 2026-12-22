import Cocoa
import WebKit
import Darwin

let origin = "http://127.0.0.1:8765"
let fm = FileManager.default
let support = fm.urls(for: .applicationSupportDirectory, in: .userDomainMask)[0].appendingPathComponent("ATLAS")
let resources = Bundle.main.resourceURL!
let backend = resources.appendingPathComponent("atlas")

@MainActor
final class Atlas: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate, WKScriptMessageHandler, NSWindowDelegate {
    var window: NSWindow!
    var web: WKWebView!
    var server: Process?
    var ollama: Process?
    var previousFrame: NSRect?
    var stopping = false
    var attempts = 0
    var connectionStarted = Date()
    var ready = false
    var workspaceLoaded = false
    var connectionEpoch = 0
    var failures = [Date]()
    var webFailures = [Date]()
    var heartbeat: Timer?
    var heartbeatMisses = 0
    var heartbeatBusy = false
    let status = NSTextField(labelWithString:"Starting ATLAS…")

    func applicationDidFinishLaunching(_ notification: Notification) {
        do { try fm.createDirectory(at: support, withIntermediateDirectories:true) }
        catch { fail(error.localizedDescription); return }
        let config = WKWebViewConfiguration()
        config.userContentController.add(self, name:"atlasPanel")
        config.preferences.isElementFullscreenEnabled = true
        config.mediaTypesRequiringUserActionForPlayback = []
        web = WKWebView(frame:.zero, configuration:config)
        web.uiDelegate = self
        web.navigationDelegate = self
        web.allowsBackForwardNavigationGestures = false
        window = NSWindow(contentRect:NSRect(x:0,y:0,width:1180,height:800),
                          styleMask:[.titled,.closable,.miniaturizable,.resizable,.fullSizeContentView],
                          backing:.buffered, defer:false)
        window.styleMask.remove(.fullSizeContentView)
        window.title = "ATLAS"
        window.minSize = NSSize(width:620,height:510)
        window.delegate = self
        window.isReleasedWhenClosed = false
        window.center()
        window.setFrameAutosaveName("ATLAS workspace")
        window.contentView = web
        status.font = .systemFont(ofSize:19,weight:.medium)
        status.translatesAutoresizingMaskIntoConstraints = false
        web.addSubview(status)
        NSLayoutConstraint.activate([status.centerXAnchor.constraint(equalTo:web.centerXAnchor),
                                     status.centerYAnchor.constraint(equalTo:web.centerYAnchor)])
        createMenus()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps:true)
        beginConnection()
    }

    func createMenus(){
        let bar = NSMenu()
        NSApp.mainMenu = bar
        func menu(_ title:String) -> NSMenu {
            let item = NSMenuItem()
            bar.addItem(item)
            let m = NSMenu(title:title)
            item.submenu = m
            return m
        }
        let app = menu("ATLAS")
        app.addItem(withTitle:"About ATLAS", action:#selector(NSApplication.orderFrontStandardAboutPanel(_:)),keyEquivalent:"")
        app.addItem(withTitle:"Settings…", action:#selector(settings),keyEquivalent:",").target = self
        app.addItem(.separator())
        app.addItem(withTitle:"Hide ATLAS",action:#selector(NSApplication.hide(_:)),keyEquivalent:"h")
        app.addItem(withTitle:"Quit ATLAS",action:#selector(NSApplication.terminate(_:)),keyEquivalent:"q")
        let file = menu("File")
        file.addItem(withTitle:"New Chat",action:#selector(newChat),keyEquivalent:"n").target = self
        file.addItem(withTitle:"Close Window",action:#selector(NSWindow.performClose(_:)),keyEquivalent:"w")
        let edit = menu("Edit")
        for (name,sel,key) in [("Undo","undo:","z"),("Redo","redo:","Z"),("Cut","cut:","x"),("Copy","copy:","c"),("Paste","paste:","v"),("Select All","selectAll:","a")] {
            edit.addItem(withTitle:name, action:NSSelectorFromString(sel),keyEquivalent:key)
        }
        edit.addItem(withTitle:"Find in Chat",action:#selector(find),keyEquivalent:"f").target = self
        let view = menu("View")
        view.addItem(withTitle:"Toggle Sidebar",action:#selector(sidebar),keyEquivalent:"s").target = self
        view.addItem(withTitle:"Command Palette",action:#selector(commands),keyEquivalent:"k").target = self
        let studio = view.addItem(withTitle:"Code Studio",action:#selector(codeStudio),keyEquivalent:"k")
        studio.keyEquivalentModifierMask = [.command,.shift]
        studio.target = self
        let talkItem = view.addItem(withTitle:"Dictate or Interrupt",action:#selector(voiceInput),keyEquivalent:"v")
        talkItem.keyEquivalentModifierMask = [.command,.option]
        talkItem.target = self
        view.addItem(withTitle:"Voice Assistant",action:#selector(voicePanel),keyEquivalent:"j").target = self
        view.addItem(withTitle:"Learning",action:#selector(learning),keyEquivalent:"l").target = self
        view.addItem(withTitle:"Diagnostics",action:#selector(diagnostics),keyEquivalent:"d").target = self
        view.addItem(withTitle:"Privacy and Recovery",action:#selector(privacyPanel),keyEquivalent:"").target = self
        view.addItem(withTitle:"Lock Workspace",action:#selector(lockWorkspace),keyEquivalent:"").target = self
        view.addItem(withTitle:"Open in Browser",action:#selector(browser),keyEquivalent:"b").target = self
        let windows = menu("Window")
        windows.addItem(withTitle:"Minimize",action:#selector(NSWindow.performMiniaturize(_:)),keyEquivalent:"m")
        windows.addItem(withTitle:"Zoom",action:#selector(NSWindow.performZoom(_:)),keyEquivalent:"")
        NSApp.windowsMenu = windows
    }
    func click(_ name:String){
        web.evaluateJavaScript("document.getElementById('\(name)')?.click()")
    }
    @objc func newChat(){click("clear")}
    @objc func settings(){click("preferences")}
    @objc func sidebar(){click("side")}
    @objc func find(){click("find-chat")}
    @objc func commands(){click("commands")}
    @objc func codeStudio(){click("open-studio")}
    @objc func voiceInput(){web.evaluateJavaScript("talk()")}
    @objc func voicePanel(){
        web.evaluateJavaScript("miniVoice(document.getElementById('voice-mini').hidden)")
    }
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, message.name == "atlasPanel",
              message.frameInfo.securityOrigin.host == "127.0.0.1",
              message.frameInfo.securityOrigin.port == 8765,
              let open = message.body as? Bool else { return }
        setPanel(open)
    }
    func setPanel(_ open: Bool){
        if open, previousFrame == nil, !window.styleMask.contains(.fullScreen) {
            previousFrame = window.frame
            window.setFrameAutosaveName("")
            window.minSize = NSSize(width:400,height:275)
            window.level = .floating
            let screen = window.screen?.visibleFrame ?? window.frame
            let target = NSRect(x:screen.maxX-472,y:screen.maxY-320,width:450,height:300)
            window.setFrame(target,display:true,animate:true)
        } else if !open, let frame = previousFrame {
            previousFrame = nil
            window.level = .normal
            window.minSize = NSSize(width:620,height:510)
            window.setFrame(frame,display:true,animate:true)
            window.setFrameAutosaveName("ATLAS workspace")
        }
    }
    func windowWillMiniaturize(_ notification: Notification){web.evaluateJavaScript("stopVoice()")}
    func applicationWillHide(_ notification: Notification){web.evaluateJavaScript("stopVoice()")}
    @objc func learning(){click("open-learning")}
    @objc func diagnostics(){web.evaluateJavaScript("toolPage('monitor')")}
    @objc func privacyPanel(){click("open-privacy")}
    @objc func lockWorkspace(){web.evaluateJavaScript("lockVault().catch(e=>notice(e.message))")}
    @objc func browser(){NSWorkspace.shared.open(URL(string:origin)!)}

    func run(_ url:URL, _ args:[String]) throws -> Process {
        let proc = Process()
        proc.executableURL = url
        proc.arguments = args
        proc.currentDirectoryURL = backend
        var env = ProcessInfo.processInfo.environment
        env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["PYTHONNOUSERSITE"] = "1"
        env.removeValue(forKey:"PYTHONPATH")
        env.removeValue(forKey:"PYTHONHOME")
        proc.environment = env
        let log = support.appendingPathComponent("ATLAS.log")
        if let attributes = try? fm.attributesOfItem(atPath:log.path), let size = attributes[.size] as? NSNumber, size.intValue > 5*1024*1024 {
            let previous = support.appendingPathComponent("ATLAS.previous.log")
            try? fm.removeItem(at:previous)
            try? fm.moveItem(at:log,to:previous)
        }
        if !fm.fileExists(atPath:log.path){fm.createFile(atPath:log.path,contents:nil,attributes:[.posixPermissions:0o600])}
        let out = try FileHandle(forWritingTo:log)
        try out.seekToEnd()
        proc.standardOutput = out
        proc.standardError = out
        try proc.run()
        return proc
    }
    func startServices() {
        let location = support.appendingPathComponent("workspace.txt")
        var state = support.appendingPathComponent("Workspace")
        if let path = try? String(contentsOf:location, encoding:.utf8).trimmingCharacters(in:.whitespacesAndNewlines),
           path.hasPrefix("/"),fm.fileExists(atPath:path) {state = URL(fileURLWithPath:path)}
        do {
            let exe = resources.appendingPathComponent("python/bin/python3.11")
            let child = try run(exe,["-B","-m","src.application.server","--state-dir",state.path])
            server = child
            child.terminationHandler = { [weak self] process in DispatchQueue.main.async {
                guard let self = self, !self.stopping, self.server === process else {return}
                self.server = nil
                self.recover("Local service exited (code \(process.terminationStatus)).")
            }}
        } catch {fail(error.localizedDescription);return}
        let req = URLRequest(url:URL(string:"http://127.0.0.1:11434/api/version")!,timeoutInterval:1)
        URLSession.shared.dataTask(with:req){_,response,_ in
            if response != nil{return}
            DispatchQueue.main.async {
                if self.stopping{return}
                for path in ["/opt/homebrew/bin/ollama","/usr/local/bin/ollama","/Applications/Ollama.app/Contents/Resources/ollama"] where fm.isExecutableFile(atPath:path) {
                    self.ollama = try? self.run(URL(fileURLWithPath:path),["serve"])
                    break
                }
            }
        }.resume()
    }
    func beginConnection(){
        connectionEpoch += 1
        attempts = 0
        connectionStarted = Date()
        connect(connectionEpoch)
    }
    func recover(_ reason:String){
        guard !stopping else {return}
        ready=false;heartbeatMisses=0;heartbeatBusy=false
        connectionEpoch += 1
        failures=failures.filter{Date().timeIntervalSince($0)<300}
        guard failures.count<3 else {fail("ATLAS could not recover after three attempts. See Library/Application Support/ATLAS/ATLAS.log.");return}
        failures.append(Date())
        let log = support.appendingPathComponent("ATLAS.log")
        if let out=try? FileHandle(forWritingTo:log){
            _ = try? out.seekToEnd()
            try? out.write(contentsOf:Data(("Recovery: "+reason+"\n").utf8))
            try? out.close()
        }
        status.stringValue="Recovering ATLAS…"
        window.title="ATLAS · Recovering local service"
        if workspaceLoaded {web.evaluateJavaScript("stopVoice(); notice('Local service is reconnecting…')")}
        let epoch=connectionEpoch
        DispatchQueue.main.asyncAfter(deadline:.now()+Double(failures.count)){
            guard !self.stopping,self.connectionEpoch==epoch else{return}
            self.attempts=0;self.connectionStarted=Date();self.connect(epoch)
        }
    }
    func stopUnresponsiveService(){
        guard let child=server, child.isRunning else {server=nil;recover("Local service did not respond.");return}
        ready=false;connectionEpoch += 1
        child.terminate()
        DispatchQueue.main.asyncAfter(deadline:.now()+8){
            if self.server === child && child.isRunning {kill(child.processIdentifier,SIGKILL)}
        }
    }
    func connect(_ epoch:Int){
        if stopping || epoch != connectionEpoch{return}
        let req=URLRequest(url:URL(string:origin+"/api/desktop")!,cachePolicy:.reloadIgnoringLocalCacheData,timeoutInterval:2)
        URLSession.shared.dataTask(with:req){data,response,_ in
            DispatchQueue.main.async {
                if self.stopping || epoch != self.connectionEpoch{return}
                if let data=data,let d=try? JSONSerialization.jsonObject(with:data) as? [String:Any],
                   d["application"] as? String=="ATLAS",d["protocol"] as? Int==11 {
                    self.ready=true;self.heartbeatMisses=0
                    if self.workspaceLoaded {
                        self.status.removeFromSuperview()
                        self.window.title="ATLAS · Local workspace"
                        self.web.evaluateJavaScript("notice(); refresh().catch(()=>{}); pump()")
                    }else{
                        self.workspaceLoaded=true
                        self.web.load(URLRequest(url:URL(string:origin+"/")!))
                    }
                    self.startHeartbeat()
                    return
                }
                if response != nil {self.fail("Port 8765 is in use by a different service or an older ATLAS build. Close it and reopen ATLAS.");return}
                if self.server==nil {self.startServices()}
                self.attempts += 1
                if Date().timeIntervalSince(self.connectionStarted)>180 {self.stopUnresponsiveService();return}
                DispatchQueue.main.asyncAfter(deadline:.now()+0.3){self.connect(epoch)}
            }
        }.resume()
    }
    func startHeartbeat(){
        if heartbeat != nil{return}
        heartbeat=Timer.scheduledTimer(withTimeInterval:10,repeats:true){[weak self] _ in
            Task { @MainActor in self?.checkHeartbeat() }
        }
    }
    func checkHeartbeat(){
        guard ready,!stopping,!heartbeatBusy else{return}
        heartbeatBusy=true
        let req=URLRequest(url:URL(string:origin+"/api/desktop")!,cachePolicy:.reloadIgnoringLocalCacheData,timeoutInterval:3)
        URLSession.shared.dataTask(with:req){data,_,_ in DispatchQueue.main.async {
            self.heartbeatBusy=false
            guard self.ready,!self.stopping else{return}
            if let data=data,let d=try? JSONSerialization.jsonObject(with:data) as? [String:Any],d["application"] as? String=="ATLAS",d["protocol"] as? Int==11 {
                self.heartbeatMisses=0
            }else{
                self.heartbeatMisses += 1
                if self.heartbeatMisses>=3 {self.stopUnresponsiveService()}
            }
        }}.resume()
    }
    func fail(_ text:String){
        let a = NSAlert()
        a.messageText = "ATLAS"
        a.informativeText = text
        a.runModal()
        NSApp.terminate(nil)
    }
    func applicationShouldTerminateAfterLastWindowClosed(_ sender:NSApplication)->Bool{true}
    func applicationWillTerminate(_ notification:Notification){
        stopping=true
        heartbeat?.invalidate()
        for p in [server,ollama].compactMap({$0}) where p.isRunning{p.terminate()}
    }
    func webView(_ webView:WKWebView,didFinish navigation:WKNavigation!) {
        setPanel(false)
        status.removeFromSuperview()
        webView.evaluateJavaScript("typeof toolPage==='function' && typeof learningAction==='function' && !!navigator.locks") {result,error in
            if result as? Bool != true { self.fail("The workspace could not load all its local tools. Reopen ATLAS.") }
            else {self.window.title="ATLAS · Local workspace"}
        }
    }
    func webViewWebContentProcessDidTerminate(_ webView:WKWebView){
        webFailures=webFailures.filter{Date().timeIntervalSince($0)<300}
        if webFailures.count>=3 {fail("The workspace repeatedly stopped responding. Reopen ATLAS to recover.");return}
        webFailures.append(Date());webView.reload()
    }
    func webView(_ webView:WKWebView,decidePolicyFor action:WKNavigationAction,decisionHandler:@escaping(WKNavigationActionPolicy)->Void){
        guard let url=action.request.url else {decisionHandler(.cancel);return}
        let local=url.scheme=="http" && url.host=="127.0.0.1" && url.port==8765
        if action.shouldPerformDownload && (local || url.scheme=="blob"){decisionHandler(.download);return}
        if action.targetFrame?.isMainFrame == false && url.scheme=="about"{decisionHandler(.allow);return}
        if local && url.path=="/"{decisionHandler(.allow);return}
        if action.navigationType == .linkActivated && (local || url.scheme=="https"){NSWorkspace.shared.open(url)}
        decisionHandler(.cancel)
    }
    func webView(_ webView:WKWebView,navigationAction:WKNavigationAction,didBecome download:WKDownload){download.delegate=self}
    func download(_ download:WKDownload,decideDestinationUsing response:URLResponse,suggestedFilename:String,completionHandler:@escaping(URL?)->Void){
        let panel=NSSavePanel()
        panel.nameFieldStringValue=(suggestedFilename as NSString).lastPathComponent
        panel.beginSheetModal(for:window){code in completionHandler(code == .OK ? panel.url:nil)}
    }
    func webView(_ webView:WKWebView,runOpenPanelWith parameters:WKOpenPanelParameters,initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping([URL]?)->Void){
        let panel=NSOpenPanel()
        panel.allowsMultipleSelection=parameters.allowsMultipleSelection
        panel.canChooseDirectories=parameters.allowsDirectories
        panel.canChooseFiles = !parameters.allowsDirectories
        panel.beginSheetModal(for:window){code in completionHandler(code == .OK ? panel.urls:nil)}
    }
    func webView(_ webView:WKWebView,runJavaScriptConfirmPanelWithMessage message:String,initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping(Bool)->Void){
        let a=NSAlert();a.messageText=message;a.addButton(withTitle:"OK");a.addButton(withTitle:"Cancel")
        a.beginSheetModal(for:window){r in completionHandler(r == .alertFirstButtonReturn)}
    }
    func webView(_ webView:WKWebView,runJavaScriptTextInputPanelWithPrompt prompt:String,defaultText:String?,initiatedByFrame frame:WKFrameInfo,completionHandler:@escaping(String?)->Void){
        let a=NSAlert();a.messageText=prompt;a.addButton(withTitle:"OK");a.addButton(withTitle:"Cancel")
        let field=NSTextField(frame:NSRect(x:0,y:0,width:320,height:26));field.stringValue=defaultText ?? ""
        a.accessoryView=field;a.window.initialFirstResponder=field
        a.beginSheetModal(for:window){r in completionHandler(r == .alertFirstButtonReturn ? field.stringValue:nil)}
    }
}
MainActor.assumeIsolated {
let app=NSApplication.shared
let delegate=Atlas()
app.setActivationPolicy(.regular)
app.delegate=delegate
withExtendedLifetime(delegate) { app.run() }
}
