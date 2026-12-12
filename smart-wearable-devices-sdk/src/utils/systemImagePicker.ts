/**
 * Android App 端图片选择统一走系统选择器（uni-chooseSystemMedia 插件）。
 *
 * 背景：经典 uni-app 的 uni.chooseImage / uni.chooseMedia 在 Android 13+ 都使用
 * DCloud 自定义相册，依赖 READ_MEDIA_IMAGES / READ_MEDIA_VIDEO。这两个权限已被
 * Google Play「照片和视频权限」政策要求移除（见 docs/GOOGLE_PLAY_SUBMISSION_PACK.md
 * 3.9），移除后相册必然选不了图。官方插件 uni-chooseSystemMedia 调起系统
 * Photo Picker，无需宽泛权限；相机仍走系统相机 Intent，也不需要相册权限。
 *
 * 其它平台（iOS App、H5、小程序）保持原有 uni.chooseImage 行为。
 */

import { t } from '@/i18n';
// #ifdef APP-PLUS
import { chooseSystemMedia } from '@/uni_modules/uni-chooseSystemImage';
// #endif

export type PickImagesOptions = {
  count?: number;
  sourceType?: Array<'album' | 'camera'>;
  sizeType?: Array<'compressed' | 'original'>;
};

export type PickedImage = {
  path: string;
  size: number;
};

type NormalizedOptions = Required<Pick<PickImagesOptions, 'count' | 'sourceType' | 'sizeType'>>;

const CANCEL_MESSAGE = 'cancel';
const PERMISSION_ERROR_CODE = 2101005;
const CANCEL_ERROR_CODE = 2101001;

const rejectCancel = (reject: (reason?: unknown) => void): void => {
  reject({ errMsg: CANCEL_MESSAGE });
};

const isAndroidApp = (): boolean => {
  try {
    const info = uni.getSystemInfoSync() as { uniPlatform?: string; platform?: string };
    const isApp = info.uniPlatform === 'app-plus' || info.uniPlatform === 'app';
    return isApp && String(info.platform || '').toLowerCase() === 'android';
  } catch {
    return false;
  }
};

/** 插件返回 file:// 开头的绝对路径；uni 的图片/上传接口统一用裸路径更稳。 */
const normalizePickedPath = (value: string): string => {
  const raw = String(value || '').trim();
  if (!raw) return '';
  return raw.startsWith('file://') ? raw.slice('file://'.length) : raw;
};

/** 系统选择器只给路径，反馈 5MB / 戒号 10MB 的校验需要 size。 */
const resolveFileSizes = (paths: string[]): Promise<PickedImage[]> =>
  Promise.all(
    paths.map(
      (path) =>
        new Promise<PickedImage>((resolve) => {
          uni.getFileInfo({
            filePath: path,
            success: (info) => resolve({ path, size: Number(info.size) || 0 }),
            fail: () => resolve({ path, size: 0 })
          });
        })
    )
  );

const pickFromSystemAlbum = (options: NormalizedOptions): Promise<PickedImage[]> =>
  new Promise((resolve, reject) => {
    // #ifdef APP-PLUS
    chooseSystemMedia({
      count: options.count,
      mediaType: ['image'],
      pageOrientation: 'auto',
      success: (result) => {
        const paths = (result.filePaths || []).map(normalizePickedPath).filter((path) => !!path);
        void resolveFileSizes(paths).then(resolve);
      },
      fail: (error) => {
        const code = Number(error?.errCode);
        if (code === CANCEL_ERROR_CODE) {
          rejectCancel(reject);
          return;
        }
        if (code === PERMISSION_ERROR_CODE) {
          reject({ errCode: code, errMsg: `permission denied: ${String(error?.errMsg || '')}` });
          return;
        }
        reject(error);
      }
    });
    return;
    // #endif
    // #ifndef APP-PLUS
    reject(new Error('当前平台不支持系统图片选择器'));
    // #endif
  });

const pickFromCamera = (options: NormalizedOptions): Promise<PickedImage[]> =>
  new Promise((resolve, reject) => {
    uni.chooseImage({
      count: options.count,
      sourceType: ['camera'],
      sizeType: options.sizeType,
      success: (result) => {
        const rawPaths = result.tempFilePaths as string[] | string | undefined;
        const paths = (Array.isArray(rawPaths) ? rawPaths : rawPaths ? [rawPaths] : []).filter(Boolean);
        const files = Array.isArray(result.tempFiles) ? result.tempFiles : [];
        const sizes = files.map((file) => Number((file as { size?: number }).size) || 0);
        resolve(paths.map((path, index) => ({ path, size: sizes[index] || 0 })));
      },
      fail: reject
    });
  });

const askCameraOrAlbum = (): Promise<'camera' | 'album' | null> =>
  new Promise((resolve) => {
    uni.showActionSheet({
      itemList: [t('拍照'), t('从相册选择')],
      success: (result) => resolve(result.tapIndex === 0 ? 'camera' : 'album'),
      fail: () => resolve(null)
    });
  });

const pickOnAndroidApp = (options: NormalizedOptions): Promise<PickedImage[]> => {
  const wantsCamera = options.sourceType.includes('camera');
  const wantsAlbum = options.sourceType.includes('album');
  if (wantsCamera && wantsAlbum) {
    return askCameraOrAlbum().then((choice) => {
      if (!choice) {
        return Promise.reject({ errMsg: CANCEL_MESSAGE });
      }
      return choice === 'camera' ? pickFromCamera(options) : pickFromSystemAlbum(options);
    });
  }
  return wantsCamera ? pickFromCamera(options) : pickFromSystemAlbum(options);
};

const pickWithChooseImage = (options: NormalizedOptions): Promise<PickedImage[]> =>
  new Promise((resolve, reject) => {
    uni.chooseImage({
      count: options.count,
      sourceType: options.sourceType,
      sizeType: options.sizeType,
      success: (result) => {
        const rawPaths = result.tempFilePaths as string[] | string | undefined;
        const paths = (Array.isArray(rawPaths) ? rawPaths : rawPaths ? [rawPaths] : []).filter(Boolean);
        const files = Array.isArray(result.tempFiles) ? result.tempFiles : [];
        const sizes = files.map((file) => Number((file as { size?: number }).size) || 0);
        resolve(paths.map((path, index) => ({ path, size: sizes[index] || 0 })));
      },
      fail: reject
    });
  });

/**
 * 选择图片。Android App：相册走系统 Photo Picker、相机走系统相机；
 * 其它平台等价于 uni.chooseImage。失败时 reject 原始错误或 { errMsg: 'cancel' }。
 */
export const pickImages = (options: PickImagesOptions = {}): Promise<PickedImage[]> => {
  const normalized: NormalizedOptions = {
    count: options.count && options.count > 0 ? options.count : 1,
    sourceType: options.sourceType?.length ? [...options.sourceType] : ['album', 'camera'],
    sizeType: options.sizeType?.length ? [...options.sizeType] : ['compressed']
  };
  return isAndroidApp() ? pickOnAndroidApp(normalized) : pickWithChooseImage(normalized);
};
