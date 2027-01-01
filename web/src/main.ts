import {createApp} from 'vue'
import App from './App.vue'
import './theme.css'
import {fail} from './studio'

const app=createApp(App)
app.config.errorHandler=(e)=>{console.error(e);fail(e)}
app.mount('#app')