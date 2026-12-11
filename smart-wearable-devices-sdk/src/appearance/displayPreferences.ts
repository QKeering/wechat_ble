import { ref, computed } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import { t } from '@/i18n';
const KEY='qkeer:v2:display-preferences';
const scale=ref(1),reducedMotion=ref(false),readError=ref('');
function read(){try{const v=uni.getStorageSync(KEY);if(v==null||v===''){scale.value=1;reducedMotion.value=false;}else{if(![1,1.25,1.5].includes(v.scale)||typeof v.reducedMotion!=='boolean')throw Error('invalid display preferences');scale.value=v.scale;reducedMotion.value=v.reducedMotion;}readError.value='';}catch{readError.value=t('显示设置暂未读取，暂用当前阅读设置');}}
read();
export function useDisplayPreferences(){onShow(read);return {scale,reducedMotion,readError,readDisplay:read,motionClass:computed(()=>reducedMotion.value?'v2-reduced-motion':''),displayStyle:computed(()=>`--v2-body-size:${32*scale.value}rpx;--v2-caption-size:${26*scale.value}rpx;--v2-small-size:${26*scale.value}rpx;--v2-heading-size:${44*scale.value}rpx;--v2-header-size:${42*scale.value}rpx;--v2-text-scale:${scale.value};--v2-animation:${reducedMotion.value?'none':'initial'};`),saveDisplay:(next:number,motion:boolean)=>{if(![1,1.25,1.5].includes(next)||typeof motion!=='boolean')throw new Error(t('不支持的显示选择'));uni.setStorageSync(KEY,{scale:next,reducedMotion:motion});const saved=uni.getStorageSync(KEY);if(!saved||saved.scale!==next||saved.reducedMotion!==motion)throw new Error(t('显示选择保存结果未确认'));scale.value=next;reducedMotion.value=motion;readError.value='';}};}
