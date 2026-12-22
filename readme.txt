HOW TO RUN: double-click Start.bat

What it does, one module at a time:
  1. copying_photo_folders.py    copies new module folders from the Pi folder, and fetches late or cut-off photos
  2. Image_Preprocessor.py       checks each photo, finds the centre and saves a 600x600 crop
  3. Module_Reports_Singles.py   runs the YOLO model and writes module_report.txt
  4. Text_Report.py              reads the reports for the overview table
  5. analyzing_ML_photos.py      copies possible defects and ALL notch images to Images_To_Review,
                                 then opens the folder you ask for by row number
Fast_Folder_to_Report.py runs these steps. Progress.py draws the progress bar and time estimate. All folders and the model path are in Folder_to_Report_config.py.

- Bad photos are skipped, listed at the end of the run and in the module's report. Re-send a good copy and
  run again: the module is graded again with it.
- The results open in your browser (Dashboard.py and Dashboard.html). Click a module name to open its photos to
  review in File Explorer. Keep the pipeline window open: the page works only while it is running.
- If the page cannot start, the same table is printed in the terminal instead.
- Closing the window is safe. The next run carries on where it stopped.
- To force a module to be graded again, delete its module_report.txt.
- Errors are saved in pipeline.log, in the Wirebond_Inspector folder on the Desktop.
- Tests: venv310\Scripts\python.exe -m unittest discover tests

----------------------------------------------
OLDER NOTES

This Repo Hosts the full controls of managing and training the Wirebond Machine Inspection, running on tensor flow.




Lessons that are important for getting this to work:


there are TWO viable approaches to building a labeled dataset:

1. USE Synced dataset --> YOLO --> use UUID stripping TF_converter Code. 

2. Use manual dataset --> YOLO W/ IMAGES -> OLD TF_converter without UUID Stripping.  




Label IMAGE LINKS BREAK when trying to automagically add photos to the tasklist
 avoid this by NOT USING YOLO w/ IMAGES




at the end of monday night i was trying to do tesnfor obj dectection api but that was too hard, 
its better that I switch to YOLOv8 becuase its simpler and will go closer to how the classiffication models went

Currently, There's a few steps to getting to a module report,

1st. Module Folder is Manualy Imported from Wirebond Machines

2nd. The Processor_Master.py and preprecoess scripts are used to crop and save those photos
into the default, caldot, unprocessed and gaurdring folders. 

3rd. Module_reports_singles.py uses the photos in default to build a module level report


Lets Streamline this into One Folder, One Repo. 

----------------------------------------------

Folder to Report (time):

20 Minutes, 16 to Preprocess, 4 to Model Grading. 

-I should remake processor master, need a "Fast" processor master. 

that happened 

But now its time to finish:  Fast_folder_to_Report.py

- its still slow as hell, but also not reliable.  lets fix that
-I was trying to get the post process in better shape. (thursday night)
i think a better approach would be to improve the FIRST center detector and / or skip it for a default crop. 
 (roughly 6/14/2026)
 to be continued.....     

(roughly 6/25/2026)
You can use Fast_folder_to_Report.py and it runs in less than 5 minutes on first initiliazation then it can analyze a module in less than 5 seconds. This allows for doing large batches of modules. 




