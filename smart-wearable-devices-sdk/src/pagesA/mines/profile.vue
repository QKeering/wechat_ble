<script setup>
import { useAppearancePage } from '@/appearance/useAppearance';
const { isV13 } = useAppearancePage();
import {useDisplayPreferences} from '@/appearance/displayPreferences';
const {displayStyle,motionClass}=useDisplayPreferences();
import { ref, computed } from 'vue';
import { onShow } from '@dcloudio/uni-app';
import { uploadImage } from '@/common/api/upload';
import { getFullUrl } from '@/utils/utils.js';
import { useUserStore } from '@/stores/user';
import { useRingBLE } from '@/composables/useRingBLE';

const { disconnect } = useRingBLE();
const userStore = useUserStore();
const DEFAULT_AVATAR = '/static/images/mine/logo3.png';
const avatarLoadFailed = ref(false);
const avatarUploading = ref(false);

const userInfo = ref({
  id: '',
  avatar: '',
  nickName: '',
  birthday: '',
  sex: '',
  height: 0,
  waist: null,
  weight: 0
});
const IP = ref('');

onShow(() => {
  avatarLoadFailed.value = false;
  Object.assign(userInfo.value, {
    id: userStore.userInfo.id,
    avatar: userStore.userInfo.avatar,
    nickName: userStore.userInfo.nickName,
    birthday: userStore.userInfo.birthday,
    sex: userStore.userInfo.sex,
    height: userStore.userInfo.height,
    waist: userStore.userInfo.waist,
    weight: userStore.userInfo.weight
  });
  IP.value = userStore.userInfo.lastIp;
});

const normalizeAvatarUrl = (value) => {
  const raw = typeof value === 'string' ? value.trim() : '';
  if (!raw || raw === '-' || ['null', 'undefined', 'none'].includes(raw.toLowerCase())) {
    return DEFAULT_AVATAR;
  }
  return getFullUrl(raw) || DEFAULT_AVATAR;
};
const avatar = computed(() => (avatarLoadFailed.value ? DEFAULT_AVATAR : normalizeAvatarUrl(userInfo.value.avatar)));
const handleAvatarError = () => {
  if (avatar.value !== DEFAULT_AVATAR) {
    avatarLoadFailed.value = true;
  }
};
const profileFields = computed(() => [
  {
    label: '昵称',
    value: userInfo.value.nickName || '未填写',
    editable: true,
    key: 'nickName'
  },
  {
    label: '生日',
    value: userInfo.value.birthday || '未填写',
    editable: true,
    key: 'birthday'
  },
  {
    label: '性别',
    value: userInfo.value.sex == '0' ? '男' : userInfo.value.sex == '1' ? '女' : '未知',
    editable: true,
    key: 'sex'
  },
  {
    label: '身高',
    value: userInfo.value.height ? `${userInfo.value.height}厘米` : '未填写',
    editable: true,
    key: 'height'
  },
  {
    label: '体重',
    value: userInfo.value.weight ? `${userInfo.value.weight}公斤` : '未填写',
    editable: true,
    key: 'weight'
  },
  {
    label: '腰围',
    value: userInfo.value.waist ? `${userInfo.value.waist}厘米` : '未填写',
    editable: true,
    key: 'waist'
  },
  {
    label: '身体测量时间',
    value: userStore.userInfo.profileMeasuredAt ? String(userStore.userInfo.profileMeasuredAt).slice(0, 16).replace('T', ' ') : '未填写',
    key: 'profileMeasuredAt', editable: true
  },
  {
    label: 'ID',
    value: IP.value || '未分配',
    editable: false,
    key: 'id'
  }
]);

const uploadFilePromise = (url) => {
  return new Promise((resolve, reject) => {
    uni.showLoading({
      title: '上传中...',
      mask: true
    });

    uploadImage({
      filePath: url,
      custom: { auth: true, catch: true, returnAll: true },
      name: 'file'
    })
      .then((res) => {
        resolve(res?.originalResponse?.data?.url ?? res?.data?.url ?? res?.data ?? res?.url ?? res);
      })
      .catch((error) => {
        reject(error.result);
      })
      .finally(() => {
        uni.hideLoading();
      });
  });
};

const onChooseAvatar = async (e) => {
  if(avatarUploading.value||!e?.detail?.avatarUrl)return;
  const identity=JSON.stringify([userStore.userInfo?.id,userStore.token]);
  const current=()=>identity===JSON.stringify([userStore.userInfo?.id,userStore.token]);
  avatarUploading.value=true;
  try {
    const uploaded=await uploadFilePromise(e.detail.avatarUrl);
    if(!current())return;
    const avatarUrl=typeof uploaded==='string'?uploaded:uploaded?.url;
    if(typeof avatarUrl!=='string'||!avatarUrl.trim())throw Error('头像上传结果未确认');
    await userStore.refreshUserInfo({avatar:avatarUrl});
    if(!current())return;
    userInfo.value.avatar=avatarUrl;avatarLoadFailed.value=false;
  }catch{
    if(current())uni.showToast({title:'头像保存失败，原头像已保留，请重试',icon:'none'});
  }finally{avatarUploading.value=false;}
};

const logoutPending = ref(false);
const handleLogout = () => {
  if(logoutPending.value)return;
  const identity=JSON.stringify([userStore.userInfo?.id,userStore.token]);
  const current=()=>identity===JSON.stringify([userStore.userInfo?.id,userStore.token]);
  logoutPending.value=true;
  uni.showModal({
    title: '提示', content: '确定要退出登录吗？', confirmColor: '#2E70FC',
    success: async (res) => {
      try {
        if(!res.confirm||!current())return;
        try { await disconnect(); } catch { /* 蓝牙断开失败不阻断当前账号退出。 */ }
        if(!current())return;
        userStore.logout();
        uni.navigateTo({url:'/pages/login/login'});
      } finally { logoutPending.value=false; }
    },
    fail:()=>{logoutPending.value=false;}
  });
};

const handleClick = (item) => {
  if (item.editable === false) return;
  if (item.key === 'profileMeasuredAt') { measurementDatePicker.value.open(); return; }
  if (item.key === 'waist') {
    uni.showModal({
      title: '腰围（厘米）', editable: true,
      content: userInfo.value.waist ? String(userInfo.value.waist) : '',
      placeholderText: '40—200，最多一位小数',
      success: async (res) => {
        if (!res.confirm) return;
        const raw = String(res.content || '').trim();
        const waist = Number(raw);
        if (!/^\d+(\.\d)?$/.test(raw) || waist < 40 || waist > 200) {
          uni.showToast({ title: '请输入40—200厘米，最多一位小数', icon: 'none' }); return;
        }
        try {
          await userStore.refreshUserInfo({ waist });
          userInfo.value.waist = waist;
        } catch (_) { uni.showToast({ title: '腰围保存失败，请重试', icon: 'none' }); }
      }
    });
    return;
  }
  if (item.label == '昵称') {
    uni.$uv.route('/pagesA/mines/editNickname?nickName=' + item.value);
    return;
  }
  if (item.label == '生日') {
    datetimePicker.value.open();
    return;
  }
  if (item.label == '性别') {
    uni.showActionSheet({
      itemList: ['男', '女'],
      success: async (res) => {
        userInfo.value.sex = res.tapIndex;
        await userStore.refreshUserInfo({ sex: userInfo.value.sex });
      }
    });
    return;
  }
  if (item.label == '身高') {
    type.value = 'height';
    heightList.value = [];
    for (let i = 100; i <= 250; i++) {
      heightList.value.push(i);
    }
    columns.value = [heightList.value];
    picker.value.open();
    return;
  }
  if (item.label == '体重') {
    type.value = 'weight';
    weightList.value = [];
    for (let i = 30; i <= 300; i++) {
      weightList.value.push(i);
    }
    columns.value = [weightList.value];
    picker.value.open();
  }
};

const measurementDatePicker = ref(null);
const confirmMeasurementDate = async (e) => {
  try { await userStore.refreshUserInfo({ profileMeasuredAt: new Date(e.value).toISOString() }); }
  catch (_) { uni.showToast({ title: '测量日期保存失败', icon: 'none' }); }
};
const datetimePicker = ref(null);
const value = ref(new Date());
const today = new Date();
const maxDate = ref(today.getTime());
const minDate = ref(new Date(today.getFullYear() - 100, today.getMonth(), today.getDate()).getTime());
const confirmDate = async (e) => {
  userInfo.value.birthday = uni.$uv.date(e.value, 'yyyy-mm-dd');
  await userStore.refreshUserInfo({ birthday: userInfo.value.birthday });
};

const type = ref('');
const heightList = ref([]);
const weightList = ref([]);
const picker = ref(null);
const columns = ref([]);
const confirm = async (e) => {
  if (type.value == 'height') {
    userInfo.value.height = e.value[0];
    await userStore.refreshUserInfo({ height: userInfo.value.height });
  }
  if (type.value == 'weight') {
    userInfo.value.weight = e.value[0];
    await userStore.refreshUserInfo({ weight: userInfo.value.weight });
  }
};
</script>

<template>
  <view class="p-30 bg-white min-h-screen" :class="[{ 'v13-page v13-subpage v13-mine-detail': isV13 },isV13?motionClass:'']" :style="isV13?displayStyle:undefined">
    <!-- 头像区域 -->
    <view class="avatar-section flex jc-center ai-center mb-60">
      <button class="uv-reset-button" open-type="chooseAvatar" :disabled="avatarUploading" @chooseavatar="onChooseAvatar">
        <view style="width: 216rpx; height: 216rpx" class="relative">
          <uv-image :src="avatar" width="216rpx" height="216rpx" radius="50rpx" @error="handleAvatarError" observe-lazy-load></uv-image>
          <view class="camera-overlay absolute bottom-0 right-0">
            <uv-image src="/static/images/mine/camera.png" width="48rpx" height="48rpx" observe-lazy-load></uv-image>
          </view>
        </view>
      </button>
    </view>

    <!-- 基本资料 -->
    <view class="info-section">
      <view class="section-title fs-36 mb-50">基本资料</view>
      <view class="info-list mb-50">
        <view v-for="(item, index) in profileFields" :key="index" @click="handleClick(item)" class="info-item pt-40 pb-40 flex jc-between ai-center fs-36">
          <view class="info-label">{{ item.label }}</view>
          <view class="info-value flex ai-center">
            <view class="text-ellipsis">{{ item.value }}</view>
            <view class="ml-20" v-if="item.editable !== false">
              <uv-icon :name="item.label == '昵称' ? 'arrow-right' : 'arrow-down'" color="#010101" size="14"></uv-icon>
            </view>
          </view>
        </view>
      </view>
      <view class="info-note fs-24 t-979797">
        注: 性别、身高、体重、腰围和出生日期将用于个性化计算您的卡消耗量和运动时的心率范围等指标。我们尊重您的隐私和数据安全，这些信息仅用于为您提供更加准确的数据。
      </view>
    </view>

    <!-- 退出登录 -->
    <view class="logout-section mt-90">
      <uv-button
        text="退出登录"
        color="#F1F3F6"
        :customTextStyle="{ color: '#FF5959', 'font-size': '36rpx' }"
        :customStyle="{
          'border-radius': '50rpx',
          padding: '64rpx 0'
        }"
        @click="handleLogout"
      ></uv-button>
      <uv-safe-bottom></uv-safe-bottom>
    </view>

    <uv-datetime-picker ref="measurementDatePicker" :minDate="minDate" :maxDate="maxDate" v-model="value" mode="datetime" @confirm="confirmMeasurementDate" title="实际身体测量时间" confirmColor="#2e70fc"></uv-datetime-picker>
    <uv-datetime-picker ref="datetimePicker" :minDate="minDate" :maxDate="maxDate" v-model="value" mode="date" @confirm="confirmDate" confirmColor="#2e70fc"></uv-datetime-picker>
    <uv-picker ref="picker" :columns="columns" @confirm="confirm" :title="type == 'height' ? '请选择身高(厘米)' : '请选择体重(公斤)'" confirmColor="#2e70fc"></uv-picker>
  </view>
</template>

<style lang="scss" scoped>
.camera-overlay {
  z-index: 1;
}

.info-item {
  border-bottom: 2rpx solid #f4f4f4;
}

.text-ellipsis {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  max-width: 400rpx; /* 可以根据实际布局调整最大宽度 */
}
</style>
