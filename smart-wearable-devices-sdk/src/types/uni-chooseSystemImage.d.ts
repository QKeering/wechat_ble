declare module '@/uni_modules/uni-chooseSystemImage' {
  export type ChooseSystemMediaErrorCode = 2101001 | 2101002 | 2101005 | 2101010;

  export interface ChooseSystemMediaError {
    errCode?: ChooseSystemMediaErrorCode;
    errMsg?: string;
  }

  export interface ChooseSystemMediaOptions {
    count: number;
    mediaType?: Array<'image' | 'video' | 'mix'>;
    pageOrientation?: 'auto' | 'landscape' | 'portrait';
    success?: (result: { filePaths: string[] }) => void;
    fail?: (result: ChooseSystemMediaError) => void;
    complete?: (result: unknown) => void;
  }

  export const chooseSystemMedia: (options: ChooseSystemMediaOptions) => void;
}
