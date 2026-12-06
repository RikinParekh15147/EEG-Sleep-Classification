import {test,expect} from '@playwright/test';

test('pipeline explains both implementations and shows actual saved weights and probabilities',async({page})=>{
 const errors:string[]=[];page.on('pageerror',error=>errors.push(error.message));
 await page.goto('/');await page.getByRole('button',{name:'Model details',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Follow the signal.'})).toBeVisible();
 await expect(page.getByRole('button',{name:'Current ensemble',exact:true})).toHaveAttribute('aria-pressed','true');
 await expect(page.getByRole('img',{name:/TinySleepNet, SeqSleepNet and SleepTransformer run in parallel/})).toBeVisible();
 await page.locator('.model-pipeline').screenshot({path:'.runtime/screenshots/pipeline-sky-blue.png'});
 await page.getByRole('button',{name:'Pipeline step 5: Fuse and calibrate',exact:true}).click();
 await expect(page.locator('#pipeline-explanation').getByText('26.60%',{exact:true})).toBeVisible();
 await expect(page.locator('#pipeline-explanation').getByText('0.6403',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Pipeline step 6: Map the night',exact:true}).click();
 await expect(page.getByText('Saved evaluated epoch · SN026 · epoch 1',{exact:true})).toBeVisible();
 await expect(page.locator('#pipeline-explanation').getByText('90.4%',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Previous SCFormer-U',exact:true}).click();
 await expect(page.getByRole('img',{name:/Convolution, self-attention and bidirectional LSTM/})).toBeVisible();
 await page.getByRole('button',{name:'Pipeline step 5: Refine N1 / N2',exact:true}).click();
 await expect(page.getByText('N1 / N2 candidates only',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Current ensemble',exact:true}).click();
 await page.getByRole('button',{name:'Pipeline step 4: Combine expertise',exact:true}).click();
 await expect(page.getByRole('img',{name:/Fitted heads, a probability stacker/})).toBeVisible();
 expect(errors).toEqual([]);
});

test('pipeline stays readable and keyboard accessible on a narrow screen',async({page})=>{
 await page.setViewportSize({width:390,height:844});
 await page.goto('/');await page.getByRole('button',{name:'Model details',exact:true}).click();
 const step=page.getByRole('button',{name:'Pipeline step 1: Read the recording',exact:true});
 await step.focus();await page.keyboard.press('Enter');await expect(step).toHaveAttribute('aria-pressed','true');
 await expect(page.getByText('C4-M1',{exact:true}).first()).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBeTruthy();
 await page.screenshot({path:'.runtime/screenshots/pipeline-mobile.png',fullPage:true});
});
