import { test, expect } from '@playwright/test';
test('checkout completes', async ({ page }) => {
  await page.goto('/cart');
  await page.waitForTimeout(5000);
  await page.click('#pay');
  await expect(page.locator('#done')).toBeVisible();
});
test('login flow', async ({ page }) => {
  await page.goto('/login');
  await expect(page.locator('#home')).toBeVisible();
});
