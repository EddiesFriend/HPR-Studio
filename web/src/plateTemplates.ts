import {cnDefaults} from './plateCN.ts'
import {jpDefaults} from './plateJP.ts'
import {usDefaults} from './plateUS.ts'

// A saved v1 recipe without "mount" keeps its original artwork and defaults.
export type PlateScope='racer'|'cop'|'eu'
export type PlateSection='US'|'CN'|'JP'|'NFS'|'Studio'
export type PlateLayout='regular'|'split'|'cn'|'jdm'
export type PlateOptions={
 template:string; number:string; line2:string; header:string; footer:string; kana:string; series:string
 mount?:'actual'|'fill'|'custom'; mountZoom?:number; mountX?:number; mountY?:number; backing?:string
 jpType?:'private'|'business'|'kei'|'kei-business'
 face:'regional'|'road'|'block'|'mono'|'slab'|'race'; border:'single'|'double'|'cut'|'off'; layout:PlateLayout
 paper:string; ink:string; accent:string; trim:string; strokeInk:string
 size:number; gap:number; tx:number; ty:number; stroke:number; shadow:number
 showNumber:boolean; imageOnly:boolean; fasteners:boolean; decoration:boolean
 source?:string; fit:'contain'|'cover'|'stretch'; off:boolean; imageOpacity:number
 zoom:number; x:number; y:number; angle:number; flipX:boolean; flipY:boolean
 contrast:number; brightness:number; saturation:number
}
export type PlateRecipe=Pick<PlateOptions,'template'|'number'>&Partial<PlateOptions>
export type PlateDesign={version:1,wide?:string[],targets:Partial<Record<PlateScope,PlateRecipe>>}
export type PlateTemplate={
 id:string; section:PlateSection; zh:string; en:string; motif:string; defaultText:string
 defaults:Partial<PlateOptions>
}
export const plateImageSettings={fit:'cover' as const,off:false,imageOnly:false,imageOpacity:100,zoom:100,x:0,y:0,angle:0,
 flipX:false,flipY:false,contrast:100,brightness:100,saturation:100}
const base:PlateOptions={
 template:'studio-coast',number:'',header:'',footer:'',line2:'',kana:'さ',series:'330',
 face:'road',layout:'regular',border:'double',gap:4,size:100,tx:0,ty:0,stroke:0,shadow:1,
 paper:'#FFFFFF',ink:'#142133',trim:'#142133',accent:'#277476',strokeInk:'#FFFFFF',
 fasteners:true,decoration:true,showNumber:true,...plateImageSettings
}

function recipe(section:PlateSection,id:string,zh:string,en:string,header:string,footer:string,
 number:string,motif:string,palette:string,extra:Partial<PlateOptions>={}):PlateTemplate{
 const [paper,ink,accent,trim]=palette.split(' ').map(s=>'#'+s)
 return {section,id,zh,en,defaultText:number,motif,defaults:{paper,ink,accent,trim,header,footer,...extra}}
}

const us:PlateTemplate[]=[
 recipe('US','us-ca','加利福尼亚','California','California','GOLDEN COAST','7SUN 452','west','FFFCF4 153771 C33142 6381A2',{border:'single'}),
 recipe('US','us-black','加州 · 复古','California · Black','CALIFORNIA','PACIFIC  •  63','FLM 715','retro','151B23 F7CE59 FBD365 D9AC42',{face:'block'}),
 recipe('US','us-ny','纽约','New York','NEW YORK','HARBOR STATE','KDP 2718','bridge','ECF6FD 18305B 1D4778 E4A842',{face:'block'}),
 recipe('US','us-fl','佛罗里达','Florida','FLORIDA','ATLANTIC RIDE','ARC 9N2','fruit','F8FAF0 155C49 EB822E 518246',{face:'road',border:'single'}),
 recipe('US','us-tx','得克萨斯','Texas','T E X A S','LONE STAR','TEX 2805','star','FAFAF6 101A22 162E53 3A4550',{face:'block',border:'single'}),
 recipe('US','us-nv','内华达','Nevada','NEVADA','DESERT HIGHWAY','741 NKS','desert','E7F9FA 123356 235F96 E55644'),
 recipe('US','us-az','亚利桑那','Arizona','ARIZONA','SONORAN TRAIL','F8A 26B','cactus','FFF1C9 592950 B94E34 5E4363',{face:'slab'}),
 recipe('US','us-hi','夏威夷','Hawaii','HAWAII','ISLAND ROUTE','KLU 745','rainbow','FCFDFB 172C4A 263F80 5C88A0',{border:'single'}),
 recipe('US','us-wa','华盛顿','Washington','WASHINGTON','CASCADE RANGE','BGC 5136','snow','F2F6FC 193E78 A62F32 496DB0'),
 recipe('US','us-or','俄勒冈','Oregon','Oregon','PACIFIC TRAIL','893 PNE','fir','F2FCF6 192E69 20735B 6391BE',{face:'slab'})
]
const cn:PlateTemplate[]=[
 recipe('CN','cn-blue','经典蓝牌','Classic blue','','','沪A·75K32','plain','1547AB FFFFFF FFFFFF F7FCFF',{layout:'cn',border:'single',gap:6,shadow:2}),
 recipe('CN','cn-green','新能源 · 渐变','Electric · Mint','','','粤B·D08271','mint','D8FCDB 092319 3DCD8C 162E20',{layout:'cn',border:'single'}),
 recipe('CN','cn-heavy','新能源 · 黄绿','Electric · Amber','','','浙A·26981F','amber','95F294 0D1F1B F5CC34 193821',{layout:'cn',border:'single'}),
 recipe('CN','cn-night','夜航 · 原创','Night drive','','','京E·132ST','matrix','112335 90FFE4 2DA899 54D9CC',{layout:'cn',border:'cut',face:'race'})
]

const jdm:PlateTemplate[]=([
 ['shinagawa','品川','Shinagawa','330','さ','13-20'],
 ['yokohama','横浜','Yokohama','300','み','20-10'],
 ['shonan','湘南','Shonan','311','な','77-76'],
 ['nerima','練馬','Nerima','341','ふ','32-09'],
 ['tama','多摩','Tama','503','と','85-65'],
 ['gunma','群馬','Gunma','530','せ','30-86'],
 ['fuji','富士山','Fuji','300','や','37-76'],
 ['osaka','大阪','Osaka','399','る','88-73'],
 ['naniwa','なにわ','Naniwa','312','わ','25-70'],
 ['kobe','神戸','Kobe','500','あ','59-30'],
 ['kei','横浜','Yokohama','580','ゆ','66-12']
]).map(([key,header,en,series,kana,number])=>{
 const yellow=key==='kei'
 return recipe('JP','jp-'+key,header+(yellow?' · 轻型':''),en+(yellow?' · Kei':''),header,'',number,
  key==='fuji'?'fuji':key==='shonan'?'shore':'plain',
  yellow?'FFD33F 171916 171916 705719':'FAFBF2 155944 196247 508374',
  {layout:'jdm',series,kana,face:'road',gap:6,border:'single',shadow:1})
})
const city:PlateTemplate[]=[
 recipe('NFS','city-olympic','奥林匹克城','Olympic City','OLYMPIC CITY','UNDERGROUND  •  03','UG 2003','night','11172D 98F4FF 97E065 5286F5',{border:'cut',face:'race'}),
 recipe('NFS','city-bayview','湾景市','Bayview','BAYVIEW','HARBOR NIGHTS','BAY 204','bay','171934 F7EDF3 F987BA 47DBC4',{face:'race'}),
 recipe('NFS','city-rockport','洛克波特','Rockport','ROCKPORT','RIVER DISTRICT','RK 2005','brick','F5EBD1 302721 81512F BC8036',{face:'slab'}),
 recipe('NFS','city-palmont','帕尔蒙特','Palmont City','PALMONT CITY','CANYON NIGHTS','PAL 006','canyon','162537 D1F4FA 71F8E0 4A9BE2',{border:'cut'}),
 recipe('NFS','city-seacrest','海峰郡','Seacrest County','SEACREST COUNTY','COASTAL COUNTY','SC 2010','shore','F9F7EA 132C50 B43441 4A92A7'),
 recipe('NFS','city-fairhaven','费尔黑文','Fairhaven','FAIRHAVEN','INDUSTRIAL QUAY','FH 2012','bridge','EFF4F7 222F50 28416D D49A2F',{face:'block'}),
 recipe('NFS','city-redview','红景郡','Redview County','REDVIEW COUNTY','MOUNTAIN PASS','RV 2013','red','262430 FFF6EF FF875E EE5347',{face:'race',border:'cut'}),
 recipe('NFS','city-ventura','文图拉湾','Ventura Bay','Ventura Bay','AFTER DARK','VB 2015','lights','191934 FFF6BE FF9C55 3FA9D6'),
 recipe('NFS','city-fortune','财富谷','Fortune Valley','FORTUNE VALLEY','DRY LAKE RUN','FV 2017','desert','FFE5AA 3F2941 8C3422 CE6952',{face:'block'}),
 recipe('NFS','city-palm','棕榈市','Palm City','Palm City','BISCAYNE DRIVE','PC 2019','palm','3B214B FFF4D6 FFAEDA 53DDD7',{face:'race'}),
 recipe('NFS','city-lakeshore','湖岸市','Lakeshore','LAKESHORE','LAKEFRONT AVE','LS 2022','lake','F0FFFF 16395A BA4136 3F9BA3',{border:'single'})
]
const studio:PlateTemplate[]=[
 recipe('Studio','studio-coast','海岸公路','Pacific shore','PACIFIC SHORE','MIDNIGHT  •  01','SKY 132','ocean','0C1634 72FEE6 FF785A 3690B2'),
 recipe('Studio','studio-ridge','群山公路','Ridgeline','HIGH DESERT','RIDGELINE  •  02','SUN 132','ridge','FFF1BD 562A53 CF745B B45368'),
 recipe('Studio','studio-neon','霓虹都市','Neon district','NIGHTLINE','MIDNIGHT LOOP','NITE 07','neon','101329 FDEEFF FF77D2 4DD8FF',{face:'race',border:'cut'}),
 recipe('Studio','studio-racing','复古竞速','Retro speed','VINTAGE RALLY','HISTORIC RUN','RS 1978','rally','FFFAE9 142645 E54428 E5A030',{face:'block'}),
 recipe('Studio','studio-circuit','赛道竞技','Circuit','CIRCUIT TEAM','SECTOR  •  03','GT 314','grid','192D32 EFF3F2 D1F547 8D9F5B',{face:'race',border:'cut'}),
 recipe('Studio','studio-minimal','极简黑白','Monochrome','STUDIO','ROAD SERIES','MONO 1','minimal','EAEAEA 16161C 31323D 1C2229',{face:'mono',border:'single',fasteners:false}),
 recipe('Studio','studio-solid','自定义纯色','Solid colour','','','HPR 01','plain','242A3B F4F6FC FF973F 59637F',{face:'road',layout:'cn',border:'off',fasteners:false})
]
const legacy=[...us,...cn,...jdm]
const serials:Record<string,string>={'us-ca':'7SUN452','us-fl':'R38 9NQ','us-az':'BZA8264','us-wa':'BGC5136'}
const regional=[...us,...cn.filter(x=>x.id!=='cn-night'),
 recipe('CN','cn-yellow','经典黄牌 · 单行','Yellow · single row','','','京A·F0236','plain','FFBE11 111111 FFFFFF 111111',{layout:'cn'}),
 recipe('CN','cn-yellow-double','经典黄牌 · 双行','Yellow · two rows','','','京A·F0236','plain','FFBE11 111111 FFFFFF 111111',{layout:'cn'}),
 ...jdm].map(t=>{
 const style=(t.section==='US'?usDefaults:t.section==='JP'?jpDefaults:cnDefaults)[t.id]
 return {...t,defaultText:serials[t.id]??t.defaultText,defaults:{...t.defaults,...style,
  mount:'actual' as const,mountZoom:100,mountX:0,mountY:0,backing:'#1B1E23'}}
})
export const templates:PlateTemplate[]=[...studio,...regional,...city]
export function getTemplate(id:string){
 const template=templates.find(p=>p.id===id)??legacy.find(p=>p.id===id)
 if(!template)throw new Error('Unknown plate template')
 return template
}
export function plateDefault(id:string):PlateOptions{
 const template=getTemplate(id)
 return {...base,...template.defaults,number:template.defaultText,template:id}
}
export function jpFields(o:PlateOptions,kind:NonNullable<PlateOptions['jpType']>){
 const office=getTemplate(o.template).defaults
 const stock=office.jpType??'private'
 const regular=stock==='kei'?'330':office.series??'330'
 const codes={private:regular,business:regular,kei:'580','kei-business':'480'}
 const kana={private:'さ',business:'あ',kei:'ゆ','kei-business':'り'}
 kana[stock]=office.kana??kana[stock]
 return {series:codes[kind],kana:kana[kind]}
}
export function plateOrigin(recipe:PlateRecipe):PlateOptions{
 const old=!recipe.mount&&legacy.find(t=>t.id===recipe.template)
 if(old)return {...base,...old.defaults,template:old.id,number:old.defaultText}
 return plateDefault(recipe.template)
}
export function expandPlate(recipe:PlateRecipe):PlateOptions{
 return {...plateOrigin(recipe),...recipe}
}
export const plateText=/^[a-zA-Z0-9 \-'.,&·•★ー・々〇〆\u3041-\u3096\u30a1-\u30fa\u3400-\u4dbf\u4e00-\u9fff]*$/u
export const provinces=Array.from('京津沪渝冀豫云辽黑湘皖鲁新苏浙赣鄂桂甘晋蒙陕吉闽贵粤青藏川宁琼')
const letters='ABCDEFGHJKLMNPQRSTUVWXYZ', digits='0123456789'
function random(s:string,n=1):string{
 return Array.from({length:n},()=>s[Math.floor(Math.random()*s.length)]).join('')
}
export function randomNumber(o:PlateOptions){
 if(o.layout==='jdm')return random('123456789')+random(digits)+'-'+random(digits,2)
 if(getTemplate(o.template).section==='CN'){
  const first=provinces.includes(o.number[0])?o.number[0]:random(provinces.join(''))
  const prefix=first+random(letters)+'·'
  if(o.template==='cn-green')return prefix+random('DF')+random(digits,5)
  if(o.template==='cn-heavy')return prefix+random(digits,5)+random('DF')
  return prefix+random(digits,2)+random(letters)+random(digits,2)
 }
 if(o.template==='us-ca')return random('123456789')+random(letters,3)+random(digits,3)
 if(o.template==='us-fl')return random('PQRSTUVWX')+random(digits,2)+' '+random(digits)+random(letters,2)
 if(o.template==='us-nv'||o.template==='us-or')return random(digits,3)+' '+random(letters,3)
 if(o.template==='us-wa'||o.template==='us-az')return random(letters,3)+random(digits,4)
 return random(letters,3)+' '+random(digits,['us-wa','us-ny','us-tx'].includes(o.template)?4:3)
}

// Keys are persistent identifiers shared by saved recipes and exported packs.
export const wideModels=[
 {key:'p2',id:'1065149',name:'Bugatti Veyron Super Sport',cop:false,both:false},
 {key:'p3',id:'1065267',name:'Gumpert Apollo Sport',cop:false,both:false},
 {key:'p4',id:'1111099',name:'Lamborghini Countach LP5000QV',cop:false,both:false},
 {key:'p5',id:'1111287',name:'Lamborghini Diablo SV',cop:false,both:false},
 {key:'p6',id:'1111341',name:'Porsche 959',cop:false,both:true},
 {key:'p7',id:'1111395',name:'Porsche 911 Turbo (1982)',cop:false,both:false},
 {key:'p8',id:'1111494',name:'Porsche 911 Speedster',cop:false,both:false},
 {key:'p9',id:'1111611',name:'Lamborghini Diablo SV',cop:true,both:false},
 {key:'p10',id:'1111618',name:'Porsche 959',cop:true,both:true},
 {key:'p11',id:'1111785',name:'Porsche 911 Speedster',cop:true,both:false},
 {key:'p12',id:'380630',name:'Pagani Zonda Cinque',cop:false,both:false},
 {key:'p13',id:'380673',name:'Pagani Zonda Cinque Roadster',cop:false,both:false},
 {key:'p14',id:'380888',name:'Mercedes SLS AMG',cop:false,both:false},
 {key:'p15',id:'529537',name:'Mercedes SLS AMG',cop:true,both:false},
 {key:'p16',id:'745251',name:'Pagani Zonda Cinque · NFS',cop:false,both:false},
 {key:'p17',id:'745296',name:'Pagani Zonda Cinque Roadster · NFS',cop:false,both:false},
 ]
export const wideKeys=wideModels.map(m=>m.key)
