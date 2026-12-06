import {test,expect} from '@playwright/test';
import fs from 'node:fs';
fs.mkdirSync('.runtime/screenshots',{recursive:true});

test('current ensemble is default and comparison changes the evaluation source',async({page})=>{
 const errors:string[]=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto('/');await expect(page.getByText('82.04%',{exact:true}).first()).toBeVisible();
 await page.getByRole('button',{name:'Results explorer',exact:true}).click();
 await expect(page.getByRole('heading',{name:'Pretrained ensemble · reserved cohort',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Evaluation',exact:true}).click();
 await expect(page.getByText('67.86%',{exact:true})).toBeVisible();await expect(page.getByText('82.04%',{exact:true})).toBeVisible();
 await page.getByRole('combobox',{name:'Evaluation model'}).selectOption('refined');
 await expect(page.getByRole('heading',{name:'Confusion matrix',exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Confidence',exact:true}).click();await expect(page.getByText(/Uncertainty = 1 − maximum final calibrated probability/)).toBeVisible();
 await page.getByRole('button',{name:'Sleep measurements',exact:true}).click();await expect(page.getByText(/deviation levels and z-scores are unavailable/)).toBeVisible();
 await page.getByRole('button',{name:'Data & Run',exact:true}).click();await expect(page.getByRole('combobox',{name:'Analysis model'})).toHaveValue('ensemble-v1');
 await page.getByRole('button',{name:'Run ensemble analysis',exact:true}).click();await expect(page.getByRole('status')).toContainText('desktop app');
 expect(errors).toEqual([]);
});

test('SN009 EDF results preserve 901 epochs and show the previous label alongside the current one',async({page})=>{
 await page.goto('/');await page.getByRole('button',{name:'Open SN009 results',exact:true}).click();
 await expect(page.getByRole('combobox',{name:'Results recording'})).toHaveValue('SN009');
 await page.getByRole('button',{name:'EEG & hypnogram',exact:true}).click();await expect(page.getByText('1 / 901',{exact:true})).toBeVisible();
 await expect(page.getByText('Previous refined stage',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Next epoch'}).click();await expect(page.getByText('2 / 901',{exact:true})).toBeVisible();
 await page.getByRole('button',{name:'Artifacts',exact:true}).click();await page.getByRole('textbox',{name:'Search artifacts'}).fill('provenance');await expect(page.getByRole('cell',{name:'provenance.json',exact:true})).toBeVisible();
});

test('fresh interface works in both themes and on a narrow screen',async({page})=>{
 await page.goto('/');await expect(page.getByText('82.04%',{exact:true}).first()).toBeVisible();
 await expect(page.locator('html')).toHaveAttribute('data-theme','light');
 await expect(page.getByRole('button',{name:'New ensemble analysis',exact:true})).toHaveCSS('color','rgb(25, 62, 97)');
 await page.screenshot({path:'.runtime/screenshots/ensemble-light.png',fullPage:true});
 await page.getByRole('button',{name:'Model details',exact:true}).click();await expect(page.getByRole('heading',{name:'What changed in the code and model'})).toBeVisible();
 await page.screenshot({path:'.runtime/screenshots/ensemble-model-comparison.png',fullPage:true});
 await page.getByRole('button',{name:'Overview',exact:true}).click();await page.getByRole('button',{name:'Toggle color theme'}).click();await expect(page.locator('html')).toHaveAttribute('data-theme','dark');
 await page.screenshot({path:'.runtime/screenshots/ensemble-dark.png',fullPage:true});
 await page.getByRole('button',{name:'Toggle color theme'}).click();await expect(page.locator('html')).toHaveAttribute('data-theme','light');
 await page.setViewportSize({width:390,height:844});await expect(page.getByRole('button',{name:'New ensemble analysis',exact:true})).toBeVisible();
 expect(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth)).toBeTruthy();
 await page.screenshot({path:'.runtime/screenshots/ensemble-mobile.png',fullPage:true});
});
