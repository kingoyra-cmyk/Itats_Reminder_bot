import 'dart:async';
import 'dart:convert';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:webview_flutter/webview_flutter.dart';
import 'package:local_auth/local_auth.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  String? saved;
  try { saved=await SharedPreferencesAsync().getString('theme'); } catch (_) {}
  runApp(AdminApp(initial:ThemeMode.values.firstWhere((v)=>v.name==saved,orElse:()=>ThemeMode.system)));
}

class AdminApp extends StatefulWidget {
  final ThemeMode initial;
  const AdminApp({super.key,required this.initial});
  @override
  State<AdminApp> createState() => _AdminAppState();
}

class _AdminAppState extends State<AdminApp> with WidgetsBindingObserver {
  static final home = Uri.https('itats-reminder-v2.vercel.app','/');
  final auth = LocalAuthentication();
  WebViewController? web;
  bool locked=true, busy=false, failed=false, logged=false, loading=false;
  late ThemeMode mode;
  int page=0;
  Timer? deadline;
  void watch(WebViewController w){
    deadline?.cancel();
    deadline=Timer(const Duration(seconds:25),(){
      if(mounted && web==w && loading){
        setState((){failed=true;loading=false;logged=false;});
      }
    });
  }
  Future<void> refresh() async {
    if(loading || locked)return;
    final w=web;
    try{
      if(w==null || failed){await start();return;}
      setState((){loading=true;logged=false;page=0;});
      watch(w);
      await w.reload();
    }catch(_){
      if(mounted)setState((){loading=false;failed=true;});
    }
  }
  static const tabs=[0,1,2,3,5];

  @override
  void initState(){
    super.initState();
    mode=widget.initial;
    WidgetsBinding.instance.addObserver(this);
  }
  @override
  void dispose(){
    deadline?.cancel();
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
      if(mounted)setState((){failed=true;loading=false;});
    } catch(_){
      if(mounted)setState((){failed=true;loading=false;});
    } finally {
      if(mounted)setState(()=>busy=false);
    }
  }
  Future<void> start() async {
    setState((){loading=true;failed=false;logged=false;page=0;});
    final w=WebViewController();
    web=w;
    watch(w);
    await w.setBackgroundColor(dark?night:const Color(0xfff5f7fb));
    await w.setJavaScriptMode(JavaScriptMode.unrestricted);
    await w.setNavigationDelegate(NavigationDelegate(
      onNavigationRequest:(r){
        final uri=Uri.tryParse(r.url);
        return uri!=null && uri.scheme=='https' && uri.host==home.host && uri.port==443 && uri.userInfo.isEmpty && uri.path=='/'
          ? NavigationDecision.navigate:NavigationDecision.prevent;
      },
      onPageStarted:(_){if(mounted && web==w && !failed){watch(w);setState((){loading=true;logged=false;});}},
      onWebResourceError:(e){if(mounted && web==w && e.isForMainFrame==true)setState((){failed=true;loading=false;});},
      onPageFinished:(_) async {
        if(!mounted || web!=w)return;
        if(failed)return;
        try {await style();} catch (_) {
          if(mounted && web==w)setState((){failed=true;loading=false;});
          return;
        }
        if(!mounted || web!=w)return;
        deadline?.cancel();
        setState(()=>loading=false);
        await w.runJavaScript("""
          (()=>{const app=document.querySelector('#app');
          if(!app)return;
          const sync=()=>PanelState.postMessage(app.hidden?'locked':'open');
          new MutationObserver(sync).observe(app,{attributes:true,attributeFilter:['hidden']});sync()})();
        """);
      },
    ));
    await w.addJavaScriptChannel('PanelState', onMessageReceived:(m){
      if(mounted && web==w && logged!=(m.message=='open'))setState((){logged=m.message=='open';page=0;});
    });
    if(mounted)setState((){});
    await w.loadRequest(home);
  }
  static const night=Color(0xff091321);
  static const surface=Color(0xff111f31);
  bool get dark=>mode==ThemeMode.dark || (mode==ThemeMode.system && WidgetsBinding.instance.platformDispatcher.platformBrightness==Brightness.dark);
  @override
  void didChangePlatformBrightness(){
    if(mode==ThemeMode.system && mounted){
      setState((){});
      style();
    }
  }
  Future<void> choose(ThemeMode next) async {
    setState(()=>mode=next);
    await style();
    try {await SharedPreferencesAsync().setString('theme',next.name);} catch (_) {}
  }
  Future<void> style() async {
    final w=web;
    if(w==null)return;
    await w.setBackgroundColor(dark?night:const Color(0xfff5f7fb));
    if(!mounted || web!=w)return;
    await w.runJavaScript('''
      (()=>{const root=document.documentElement;
      let s=document.getElementById('mobile-theme');
      if(!s){s=document.createElement('style');s.id='mobile-theme';
        s.textContent=${jsonEncode(css)};document.head.appendChild(s);}
      root.classList.toggle('night',$dark);
      })();
    ''');
  }
  static const css=r'''
    body{padding-bottom:12px}
    input,select,textarea{font-size:16px!important}
    #login{width:min(380px,92vw)}
    .night{color-scheme:dark;--bg:#091321;--surface:#111f31;--line:#2b3d53;--text:#edf4ff;--dim:#afc1d8;--accent:#91c7ff;--field:#0b1727;--raised:#1b3049}
    .night,.night body{background:var(--bg);color:var(--text);scrollbar-color:#496786 var(--bg)}
    .night body{accent-color:var(--accent)}
    .night :is(aside,header,.panel,dialog){background:var(--surface);border-color:var(--line);color:var(--text)}
    .night .panel{box-shadow:0 3px 12px #02081124}
    .night :is(.muted,small,.cards .bar,.bottom,p,#quick p,#smart p){color:var(--dim)}
    .night :is(.line,.bottom,td,th,#smart .smartgroup){border-color:var(--line)}
    .night .metric{color:#fff}
    .night :is(button,select,input:not([type=checkbox]),textarea,pre,option){
      background:var(--field);border-color:#415874;color:var(--text)}
    .night :is(aside button,.link){background:transparent;color:var(--dim)}
    .night button:hover:not(:disabled){background:var(--raised);color:var(--text)}
    .night :is(.link,a,#quick output){color:var(--accent)}
    .night aside button.selected,.night aside button.selected:hover{background:#193c61;color:#b4dbff}
    .night :is(button.blue,.logo){background:#80bdff;color:#041b35;border-color:#80bdff}
    .night button.blue:hover:not(:disabled){background:#add5ff;color:#041b35}
    .night button:disabled{opacity:.62}
    .night :focus-visible{outline:2px solid #86d6ff;outline-offset:2px}
    .night ::placeholder{color:#99abc1;opacity:1}
    .night ::selection{background:#305d8d;color:#fff}
    .night th{background:#172940;color:#c1d4ec}
    .night tr:hover td{background:#16293f}
    .night .pill{background:#26384d;color:#caddf4}
    .night .good{background:#123b35;color:#78edc2}
    .night .warn{background:#43331e;color:#ffd087}
    .night .bad{background:#472637;color:#ffadbb}
    .night .cards .tile{background:#193c61!important;color:#9bceff!important}
    .night .cards .panel:nth-child(2) .tile{background:#123b35!important;color:#78edc2!important}
    .night .cards .panel:nth-child(3) .tile{background:#342951!important;color:#d1b9ff!important}
    .night .cards .panel:nth-child(4) .tile{background:#43331e!important;color:#ffd087!important}
    .night .mini.tg{background:#174364;color:#96dcff}
    .night .mini.wa{background:#123b35;color:#78edc2}
    .night #smart .toggle input{background:#536781}
    .night #smart .toggle input:checked{background:#80bdff}
    .night #smart .toggle input:checked:before{background:#04213c}
    .night dialog{box-shadow:0 16px 54px #0008}
    .night dialog::backdrop{background:#020811bf}
    .night pre{border:1px solid var(--line);border-radius:9px}
    .night #toast{background:#223c58;border:1px solid #517398;color:#fff;max-width:90vw}
    @media(max-width:540px){header{height:auto;flex-wrap:wrap;gap:8px;padding:12px 14px}header .row{gap:8px}.cards .bar{gap:6px}.tile{width:30px;height:30px}.cards .panel{padding:12px}}
  ''';
  @override
  Widget build(BuildContext context){
    return MaterialApp(title:'ITATS Reminder Admin',debugShowCheckedModeBanner:false,themeMode:mode,
      theme:ThemeData(colorSchemeSeed:const Color(0xff1260de)),
      darkTheme:ThemeData(
        colorScheme:ColorScheme.fromSeed(seedColor:const Color(0xff80bdff),brightness:Brightness.dark).copyWith(
          surface:surface,primary:const Color(0xff80bdff),onSurface:const Color(0xffedf4ff)),
        scaffoldBackgroundColor:night,
        appBarTheme:const AppBarTheme(backgroundColor:night,foregroundColor:Color(0xffedf4ff),surfaceTintColor:Colors.transparent,systemOverlayStyle:SystemUiOverlayStyle.light),
        navigationBarTheme:const NavigationBarThemeData(backgroundColor:surface,indicatorColor:Color(0xff193c61),surfaceTintColor:Colors.transparent),
      ),
      home:Builder(builder:(ctx)=>Scaffold(
        appBar:locked?null:AppBar(title:const FittedBox(fit:BoxFit.scaleDown,child:Text('ITATS Reminder Admin',style:TextStyle(fontSize:18,fontWeight:FontWeight.bold))),
          actions:[
            IconButton(tooltip:'Muat ulang',icon:const Icon(Icons.refresh),onPressed:loading?null:refresh),
            PopupMenuButton<ThemeMode>(
              tooltip:'Tema',initialValue:mode,onSelected:choose,
              icon:Icon(mode==ThemeMode.system?Icons.brightness_auto_outlined:dark?Icons.dark_mode_outlined:Icons.light_mode_outlined),
              itemBuilder:(_)=>[
                for(final item in ThemeMode.values) CheckedPopupMenuItem(
                  value:item,checked:item==mode,
                  child:Text(item==ThemeMode.system?'Ikuti sistem':item==ThemeMode.light?'Terang':'Gelap')),
              ]),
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
          ])))):failed?Center(child:FilledButton(onPressed:refresh,child:const Text('Muat ulang dashboard'))):
          Stack(children:[if(web!=null)WebViewWidget(key:ObjectKey(web),controller:web!),if(loading)Positioned.fill(child:ColoredBox(color:dark?night:const Color(0xfff5f7fb),child:const Center(child:CircularProgressIndicator())))])),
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
