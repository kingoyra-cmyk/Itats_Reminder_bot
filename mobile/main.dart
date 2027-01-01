import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:local_auth/local_auth.dart';

void main() => runApp(const AdminApp());

class AdminApp extends StatefulWidget {
  const AdminApp({super.key});
  @override
  State<AdminApp> createState() => _AdminAppState();
}

class _AdminAppState extends State<AdminApp> with WidgetsBindingObserver {
  static final home = Uri.https('itats-reminder-v2.vercel.app','/');
  final auth = LocalAuthentication();
  WebViewController? web;
  bool locked=true, busy=false, failed=false, logged=false, loading=false;
  ThemeMode mode=ThemeMode.system;
  int page=0;
  static const tabs=[0,1,2,3,5];

  @override
  void initState(){
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }
  @override
  void dispose(){
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }
  @override
  void didChangeAppLifecycleState(AppLifecycleState state){
    if(state==AppLifecycleState.paused && !locked){
      setState(()=>locked=true);
    }
  }
  Future<void> unlock() async {
    if(busy)return;
    setState(()=>busy=true);
    try {
      final ok=await auth.authenticate(localizedReason:'Buka panel admin ITATS dengan kunci layar HP',persistAcrossBackgrounding:true);
      if(!ok || !mounted)return;
      setState(()=>locked=false);
      if(web==null)await start();
    } on PlatformException {
      if(mounted)setState(()=>failed=true);
    } catch(_){
      if(mounted)setState(()=>failed=true);
    } finally {
      if(mounted)setState(()=>busy=false);
    }
  }
  Future<void> start() async {
    setState((){loading=true;failed=false;logged=false;page=0;});
    final w=WebViewController();
    web=w;
    await w.setJavaScriptMode(JavaScriptMode.unrestricted);
    await w.setNavigationDelegate(NavigationDelegate(
      onNavigationRequest:(r){
        final uri=Uri.tryParse(r.url);
        return uri!=null && uri.scheme=='https' && uri.host==home.host && uri.port==443 && uri.userInfo.isEmpty && uri.path=='/'
          ? NavigationDecision.navigate:NavigationDecision.prevent;
      },
      onPageStarted:(_){if(mounted && web==w)setState((){loading=true;logged=false;});},
      onWebResourceError:(e){if(mounted && web==w && e.isForMainFrame==true)setState((){failed=true;loading=false;});},
      onPageFinished:(_) async {
        if(!mounted || web!=w)return;
        setState(()=>loading=false);
        await style();
        await w.runJavaScript("""
          (()=>{const app=document.querySelector('#app');
          if(!app)return;
          const sync=()=>PanelState.postMessage(app.hidden?'locked':'open');
          new MutationObserver(sync).observe(app,{attributes:true,attributeFilter:['hidden']});sync()})();
        """);
      },
    ));
    await w.addJavaScriptChannel('PanelState', onMessageReceived:(m){
      if(mounted && web==w)setState((){logged=m.message=='open';page=0;});
    });
    if(mounted)setState((){});
    await w.loadRequest(home);
  }
  Future<void> style() async {
    final dark=mode==ThemeMode.dark || (mode==ThemeMode.system && WidgetsBinding.instance.platformDispatcher.platformBrightness==Brightness.dark);
    await web?.runJavaScript("""
      (()=>{let s=document.getElementById('mobile-theme')||document.createElement('style');
      s.id='mobile-theme';s.textContent=\x60
      body{padding-bottom:12px} input,select,textarea{font-size:16px!important}
      body.mobile-dark{background:#081526;color:#edf4ff;color-scheme:dark}
      .mobile-dark :is(header,aside,.panel,nav,article,.layout,.sheet,dialog){background:#102139!important;color:#edf4ff!important;border-color:#29415e!important}
      .mobile-dark :is(h1,h2,h3,label,b,.metric,td,.line,nav button){color:#edf4ff!important}
      .mobile-dark :is(p,small,th,.bottom){color:#aec3db!important}
      .mobile-dark :is(input:not([type=checkbox]),textarea,select,th){background:#0b192c!important;color:#edf4ff!important;border-color:#355676!important}
      .mobile-dark :is(td,.line,.bar){border-color:#29415e!important}
      .mobile-dark button.link{color:#85caff}
      \x60;document.head.appendChild(s);document.body.classList.toggle('mobile-dark',$dark)})();
    """);
  }
  @override
  Widget build(BuildContext context){
    return MaterialApp(debugShowCheckedModeBanner:false,themeMode:mode,
      theme:ThemeData(colorSchemeSeed:const Color(0xff1260de)),
      darkTheme:ThemeData(brightness:Brightness.dark,colorSchemeSeed:const Color(0xff5fb7ff)),
      home:Builder(builder:(ctx)=>Scaffold(
        appBar:locked?null:AppBar(title:const Text('ITATS Reminder',style:TextStyle(fontWeight:FontWeight.bold)),
          actions:[
            IconButton(tooltip:'Muat ulang',icon:const Icon(Icons.refresh),onPressed:start),
            IconButton(tooltip:'Tema',icon:const Icon(Icons.contrast),onPressed:(){
              setState(()=>mode=Theme.of(ctx).brightness==Brightness.dark?ThemeMode.light:ThemeMode.dark);
              style();
            }),
            IconButton(tooltip:'Kunci',icon:const Icon(Icons.lock_outline),onPressed:()=>setState(()=>locked=true))
          ]),
        body:SafeArea(child:locked?Container(width:double.infinity,color:const Color(0xff04142e),
          padding:const EdgeInsets.all(24),child:Center(child:SingleChildScrollView(child:Column(children:[
            const Icon(Icons.notifications_active_rounded,size:86,color:Color(0xff4099ff)),
            const SizedBox(height:24),
            const Text('ITATS Reminder',style:TextStyle(color:Colors.white,fontSize:30,fontWeight:FontWeight.w800)),
            const Text('A D M I N',style:TextStyle(color:Color(0xff5de9df),fontSize:14)),
            const SizedBox(height:44),
            FilledButton.icon(onPressed:busy?null:unlock,icon:const Icon(Icons.fingerprint),label:const Text('Buka dashboard')),
            const SizedBox(height:16),
            Text(failed?'Periksa kunci layar dan koneksi, lalu coba lagi.':'Gunakan sidik jari atau PIN perangkat.',textAlign:TextAlign.center,style:const TextStyle(color:Color(0xffc5d5ec)))
          ])))):failed?Center(child:FilledButton(onPressed:start,child:const Text('Coba hubungkan kembali'))):
          Stack(children:[if(web!=null)WebViewWidget(key:ObjectKey(web),controller:web!),if(loading)const LinearProgressIndicator()])),
        bottomNavigationBar:!logged||locked||failed?null:NavigationBar(selectedIndex:page,onDestinationSelected:(i){
          setState(()=>page=i);web?.runJavaScript('go('+tabs[i].toString()+')');
        },destinations:const [
          NavigationDestination(icon:Icon(Icons.dashboard_outlined),label:'Beranda'),
          NavigationDestination(icon:Icon(Icons.people_outline),label:'Akun'),
          NavigationDestination(icon:Icon(Icons.campaign_outlined),label:'Siaran'),
          NavigationDestination(icon:Icon(Icons.history),label:'Riwayat'),
          NavigationDestination(icon:Icon(Icons.notifications_outlined),label:'Atur')
        ])
      )));
  }
}
