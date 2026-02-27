<script setup lang="ts">
import { darkTheme } from 'naive-ui'
import DefaultLayout from '@/layouts/DefaultLayout.vue'
</script>

<template>
  <n-config-provider :theme="darkTheme">
    <n-message-provider>
      <n-dialog-provider>
        <DefaultLayout>
          <router-view />
        </DefaultLayout>
      </n-dialog-provider>
    </n-message-provider>
  </n-config-provider>
</template>

<style>
* {
  margin: 0;
  padding: 0;
  box-sizing: border-box;
}

body {
  font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
  background: #0f172a;
  color: #e2e8f0;
  overflow: hidden;
  height: 100vh;
}

#app {
  height: 100vh;
}

code, pre, .mono {
  font-family: 'JetBrains Mono', monospace;
}
</style>
