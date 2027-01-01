<script setup lang="ts">
import {computed,ref} from 'vue'
import {Archive,ShieldAlert,ShieldCheck,Layers,Gamepad2,LoaderCircle} from 'lucide-vue-next'
import {text as t,tr} from '../locale'
import {activeJobs,backupBlock,backupChoice,backupPrompt,cancelJob,checkChanges,db,navigate,run,session} from '../studio'
import Modal from './Modal.vue'

// Keep the design, file selection and staged revision IDs intact during setup.
const request=backupPrompt.value!
const pending=ref(false),error=ref(''),job=ref('')
const progress=computed(()=>activeJobs.value.find(j=>j.id===job.value))
const blocked=computed(()=>db.value?.details.game!==request.game?t('游戏目录已更换，请重新选择素材。','Game folder changed. Select the assets again.'):backupBlock.value)
const linked=computed(()=>!!db.value?.details.backup)
const occupied=computed(()=>activeJobs.value.some(j=>['connect','backup','verify','recover','apply','queue_apply'].includes(j.action)))
function close(){if(!pending.value)backupPrompt.value=undefined}
function manage(full=false){
 if(pending.value)return
 backupChoice.value=full?'full':'demand'
 close()
 navigate('backup')
}
async function next(){
 if(pending.value||blocked.value||occupied.value)return
 error.value=''
 pending.value=true
 try{
  if(!linked.value){
   if(session.value.gameOn)return
   await run('backup',{mode:'demand',newVersion:false},{focus:true,refresh:true,onId:id=>job.value=id})
  }
  if(!linked.value||blocked.value){
   error.value=blocked.value||tr('备份或游戏版本需要检查')
   return
  }
  backupPrompt.value=undefined
  await checkChanges(request.items,request.label)
 }catch(e){
  error.value=e instanceof Error?e.message:String(e)
 }finally{
  pending.value=false
 }
}
</script>
<template>
 <Modal :title="blocked?tr('备份或游戏版本需要检查'):linked?t('备份已就绪','Backup ready'):t('首次应用前，先保护你的文件','Protect your files before applying')" :locked="pending" :width="590" @close="close">
  <template #icon><ShieldAlert v-if="blocked"/><ShieldCheck v-else/></template>
  <div class="stack gap12 setup" data-backup-prompt>
   <div class="row gap8"><Layers/><b class="ellipsis">{{request.label}}</b></div>
   <p v-if="blocked" class="callout error wrap" role="alert">{{blocked}}</p>
   <template v-else-if="!linked">
    <p>{{t('启用按需备份会核对游戏版本，备份找到的存档和配置。安装目录不会整份复制。','On-demand backup verifies the game version and saves any profiles and settings it finds. It skips copying the full installation.')}}</p>
    <p>{{t('每个游戏文件只在首次写入前备份并校验。此前由其他工具做的修改也会保留。以后会复用这份副本。','Studio backs up and verifies each game file just before it first writes to it. Changes by other tools up to that point are included. Studio reuses the copy later.')}}</p>
    <p class="small muted">{{t('此版本选定备份方式后不可切换。下一步仅检查修改，确认后才会写入游戏。','Backup mode is fixed for this game version. The next step is a review. No changes are applied until you confirm.')}}</p>
    <div class="callout" v-if="session.gameOn"><Gamepad2/>{{tr('请先退出游戏再建立备份。')}}</div>
   </template>
   <p v-else>{{t('下一步会检查这次选择的素材，确认后才会写入。','Next, review the selected assets. You will still need to confirm before applying.')}}</p>
   <div class="stack gap6" v-if="progress" role="status">
    <div class="spread small"><span class="ellipsis">{{progress.detail||progress.title}}</span><b>{{Math.floor(progress.progress*100)}}%</b></div>
    <div class="progress"><i :style="{width:progress.progress*100+'%'}"/></div>
   </div>
   <p class="callout error wrap" v-if="error&&error!==blocked" role="alert">{{error}}</p>
  </div>
  <template #actions>
   <button v-if="pending" class="btn" :disabled="!progress?.canCancel" @click="cancelJob(job)"><LoaderCircle class="spinner"/>{{progress?.canCancel?tr('取消'):t('正在检查','Checking')}}</button>
   <template v-else>
    <button class="tool" @click="close" data-backup-cancel>{{tr('取消')}}</button>
    <span class="grow"/>
    <button class="btn" :class="{primary:blocked}" @click="manage(!linked&&!blocked)" data-backup-manage><Archive/>{{blocked||linked?tr('备份管理'):t('选择完整备份','Choose full backup')}}</button>
    <button v-if="!blocked" class="btn primary" :disabled="occupied||(!linked&&session.gameOn)" @click="next" data-backup-demand><ShieldCheck/>{{linked?t('继续检查','Continue review'):t('启用按需备份并检查','Enable on-demand & review')}}</button>
   </template>
  </template>
 </Modal>
</template>
<style scoped>
.setup p{line-height:1.65}
.setup .row svg{color:var(--accent)}
:global(.modal:has(.setup) .modal-footer){flex-wrap:wrap}
</style>
