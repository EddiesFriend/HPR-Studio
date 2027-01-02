import {ref,shallowRef} from 'vue'
import type {Design} from './dashboard'
import type {PlateDesign} from './plate'

// A handoff lasts until the destination designer opens it. Existing saved
// work remains intact until the user explicitly saves in that editor.
export const droppedPack=ref('')
export const incomingHud=shallowRef<HudRecipe|null>(null)
export const incomingPlate=shallowRef<PlateDesign|null>(null)

export type PackKind='hud'|'plate'|'decals'|'collection'
export type HudRecipe={key:string,keys:string[],design:Design}
export type DecalRecipe={key:string,source:string,icon:boolean,picker:boolean,compensate:boolean}
export type FileSource={path:string}|{id:string}|{selection:Selection}
export interface Selection {
 name:string
 author:string
 description:string
 hud:{key:string,keys:string[],revision:string}|null
 plate:string|null
 decals:string[]
}
export type SavedPack={id:string,sha:string,kind:PackKind,name:string,author:string,updated:string,bytes:number}
export interface PackCatalog {
 hud:{key:string,revision:string,updated:string}[]
 plate:{revision:string,updated:string}|null
 decals:{key:string,token:string,updated:string}[]
 saved:SavedPack[]
 undo?:{id:string,ticket:string,added:boolean,count:number}|null
}
export interface Manifest {
 name:string
 author:string
 description:string
 kind:PackKind
 images:Record<string,{width:number,height:number,bytes:number}>
 designs:{hud?:HudRecipe,plate?:PlateDesign,decals?:DecalRecipe[]}
}
export interface Inspection {
 manifest:Manifest
 sha:string
 bytes:number
 urls:Record<string,string>
 pins:Record<string,{sha:string,draft:string|null}>
 free:number
 estimate:number
}
export type Preview={preview:HTMLCanvasElement,items:Record<string,unknown>[]}
