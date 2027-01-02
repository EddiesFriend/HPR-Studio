import {tr,text} from './locale'
import {IdCard,PackageOpen,Gauge,LayoutDashboard,Sticker,Image,Film,BookHeart,Map,Route,Timer,Layers3,History,ShieldCheck,Settings2,Inbox} from 'lucide-vue-next'
import type {Page} from './model'

export const pages:{id:Page;label:string;icon:typeof Image;hotkey?:string}[][]=[
 [
 {id:'home',get label(){return tr('素材总览')},icon:LayoutDashboard,hotkey:'1'},
 {id:'decal',get label(){return tr('车辆贴图')},icon:Sticker,hotkey:'2'},
 {id:'loading',get label(){return tr('赛事加载图')},icon:Image,hotkey:'3'},
 {id:'video',get label(){return tr('背景视频')},icon:Film,hotkey:'4'},
 {id:'favorites',get label(){return tr('收藏')},icon:BookHeart,hotkey:'5'}
 ],
 [
 {id:'dashboard',get label(){return text('驾驶界面设计器','HUD Designer')},icon:Gauge,hotkey:'6'},
 {id:'plate',get label(){return text('车牌设计器','Plate Designer')},icon:IdCard,hotkey:'7'}
 ],
 [
 {id:'map',get label(){return tr('赛事地图')},icon:Map},
 {id:'research',get label(){return tr('素材研究')},icon:Route},
 {id:'startup',get label(){return tr('启动设置')},icon:Timer}
 ],
 [
 {id:'schemes',get label(){return tr('自定义方案')},icon:Layers3},
 {id:'sharing',get label(){return text('创意分享','Sharing')},icon:PackageOpen,hotkey:'8'},
 {id:'pending',get label(){return tr('待应用')},icon:Inbox},
 {id:'history',get label(){return tr('修改记录')},icon:History},
 {id:'backup',get label(){return tr('备份管理')},icon:ShieldCheck}
 ],
 [{id:'settings',get label(){return tr('设置')},icon:Settings2}]
]
import {computed} from 'vue'
export const labels=computed(()=>[tr('素材库'),text('个性化设计','Design'),tr('探索'),tr('管理'),''])
export const allPages=pages.flat()
export const collection:Page[]=['loading','decal','video','favorites','extra']