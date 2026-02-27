import { useMessage } from 'naive-ui'

export function useToast() {
  const message = useMessage()

  return {
    success: (msg: string) => message.success(msg),
    error: (msg: string) => message.error(msg),
    info: (msg: string) => message.info(msg),
    warning: (msg: string) => message.warning(msg),
  }
}
